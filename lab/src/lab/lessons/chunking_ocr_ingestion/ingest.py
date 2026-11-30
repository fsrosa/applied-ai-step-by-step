"""Lesson-level prepare: cached conversions → chunk → embed → exact pgvector collections."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from lab.adapters.tokens import TiktokenCounter
from lab.domain.conversion import Conversion, ConversionMissing, ConvertOptions
from lab.lesson_api import CallEstimate, PrepareContext
from lab.lessons.chunking_ocr_ingestion.chunkers import (
    Chunk,
    fixed_page_windows,
    recursive_page_split,
    section_chunks_from_layout,
)
from lab.lessons.chunking_ocr_ingestion.dataset import (
    INFO,
    SUBSET_DOC_IDS,
    SUBSET_PAGES,
    ManualQuery,
    pdf_filename,
)
from lab.lessons.chunking_ocr_ingestion.docling_model import to_items
from lab.lessons.chunking_ocr_ingestion.documents import LAYOUT, OCR_ALL, TEXT_LAYER
from lab.lessons.chunking_ocr_ingestion.pages import (
    OCR_MIN_CHARS,
    PageRef,
    PageText,
    cer,
    header_chunk_share,
    needs_ocr,
    normalise,
    running_headers,
)
from lab.lessons.chunking_ocr_ingestion.scoring import INDEXED_MIN_CHARS, IngestFacts
from lab.ports import VectorItem, VectorStore

EMBED_DIM = 1024
EMBED_BATCH = 64
STORE_PREFIX = "lab_chunking_ocr_ingestion"
MAX_TOKENS_FIXED = 400
OVERLAP_RECURSIVE = 60
MAX_TOKENS_LAYOUT = 400
MAX_TOKENS_LARGE = 1_200
TABLE_MAX = 800

VariantId = Literal[
    "text_layer_fixed",
    "ocr_fallback_fixed",
    "ocr_all_fixed",
    "recursive_overlap",
    "layout_sections",
    "layout_large",
]

VARIANT_IDS: tuple[VariantId, ...] = (
    "text_layer_fixed",
    "ocr_fallback_fixed",
    "ocr_all_fixed",
    "recursive_overlap",
    "layout_sections",
    "layout_large",
)

# Index embedding estimate (≤ 550k tokens/variant x 6, OpenCode Go list $0.01 / 1M).
PREPARE_EMBED_TOKENS = 550_000 * 6


@dataclass
class VariantIndex:
    store_name: str
    store: VectorStore
    chunk_by_id: dict[str, Chunk]
    indexed_chars: dict[str, int]  # PageRef.key() → chars contributed to the index
    facts: IngestFacts
    engines: list[str]


@dataclass
class IngestResources:
    indexes: dict[str, VariantIndex] = field(default_factory=dict)


def _counter() -> TiktokenCounter:
    return TiktokenCounter("o200k_base")


async def _require_conversion(
    pctx: PrepareContext, data: bytes, filename: str, options: ConvertOptions
) -> Conversion:
    if pctx.converter is None:
        raise ConversionMissing(
            "no converter; run `make ocr-up && lab convert chunking-ocr-ingestion`"
        )
    return await pctx.converter.convert(data, filename=filename, options=options)


def _pages_from_text_layer(doc_id: str, conversion: Conversion) -> list[PageText]:
    return [PageText(PageRef(doc_id, i), text) for i, text in enumerate(conversion.text_by_page)]


async def _ocr_fallback_pages(
    pctx: PrepareContext, doc_id: str, data: bytes, filename: str, text_layer: Conversion
) -> tuple[list[PageText], list[Conversion]]:
    pages: list[PageText] = []
    used: list[Conversion] = [text_layer]
    for i, text in enumerate(text_layer.text_by_page):
        if needs_ocr(text, OCR_MIN_CHARS):
            single = await _require_conversion(
                pctx,
                data,
                filename,
                ConvertOptions(
                    extractor="docling",
                    ocr="force",
                    layout=False,
                    page_range=(i + 1, i + 1),
                ),
            )
            used.append(single)
            ocr_text = single.text_by_page[0] if single.text_by_page else ""
            pages.append(PageText(PageRef(doc_id, i), ocr_text))
        else:
            pages.append(PageText(PageRef(doc_id, i), text))
    return pages, used


def _chunk_fixed(pages: Sequence[PageText], count: Any, prefix: str) -> list[Chunk]:
    return fixed_page_windows(
        pages, count, max_tokens=MAX_TOKENS_FIXED, overlap=0, id_prefix=prefix
    )


def _chunk_recursive(pages: Sequence[PageText], count: Any, prefix: str) -> list[Chunk]:
    return recursive_page_split(
        pages,
        count,
        max_tokens=MAX_TOKENS_FIXED,
        overlap=OVERLAP_RECURSIVE,
        id_prefix=prefix,
    )


def _indexed_chars(chunks: Sequence[Chunk]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for chunk in chunks:
        share = len(normalise(chunk.text)) // max(len(chunk.pages), 1)
        for ref in chunk.pages:
            totals[ref.key()] = totals.get(ref.key(), 0) + share
    return totals


def _facts(
    *,
    pages: Sequence[PageText],
    chunks: Sequence[Chunk],
    conversions: Sequence[Conversion],
    chunk_ms: float,
    pages_ocr: int,
    cer_value: float | None,
    headers: set[str],
) -> IngestFacts:
    convert_ms = sum(c.elapsed_ms for c in conversions)
    n_pages = max(len(pages), 1)
    mean_tokens = (sum(c.tokens for c in chunks) / len(chunks)) if chunks else 0.0
    return IngestFacts(
        pages_total=len(pages),
        pages_low_text=sum(1 for p in pages if needs_ocr(p.text)),
        pages_ocr=pages_ocr,
        chunks=len(chunks),
        mean_chunk_tokens=mean_tokens,
        cer_ocr_vs_text_layer=cer_value,
        header_chunk_share=header_chunk_share([c.text for c in chunks], headers),
        docs=len({p.ref.doc_id for p in pages}),
        ingest_ms_per_page=(convert_ms + chunk_ms) / n_pages,
    )


async def _embed_upsert(
    pctx: PrepareContext, store_name: str, chunks: Sequence[Chunk]
) -> VectorStore:
    embedder = pctx.embedder
    if embedder is None:
        raise RuntimeError("chunking-ocr-ingestion needs the 'embedder' role")
    store = pctx.vector_store(store_name, EMBED_DIM, exact=True)
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start : start + EMBED_BATCH]
        vectors = (await embedder.embed([c.text for c in batch])).vectors
        items = [
            VectorItem(
                id=c.id,
                vector=list(vectors[i]),
                text=c.text,
                metadata={
                    "pages": [p.key() for p in c.pages],
                    "tokens": c.tokens,
                },
            )
            for i, c in enumerate(batch)
        ]
        await store.upsert(items)
    return store


async def prepare(pctx: PrepareContext, _samples: Sequence[ManualQuery]) -> IngestResources:
    count = _counter().count
    # Load every subset PDF once.
    pdfs: dict[str, tuple[bytes, str]] = {}
    for doc_id in SUBSET_DOC_IDS:
        filename = pdf_filename(doc_id)
        path = await pctx.files.file(INFO, filename)
        pdfs[doc_id] = (path.read_bytes(), filename)

    text_by_doc: dict[str, list[PageText]] = {}
    text_conversions: dict[str, Conversion] = {}
    for doc_id, (data, filename) in pdfs.items():
        conv = await _require_conversion(pctx, data, filename, TEXT_LAYER)
        text_conversions[doc_id] = conv
        text_by_doc[doc_id] = _pages_from_text_layer(doc_id, conv)

    ocr_fallback_by_doc: dict[str, list[PageText]] = {}
    ocr_fallback_used: dict[str, list[Conversion]] = {}
    for doc_id, (data, filename) in pdfs.items():
        pages, used = await _ocr_fallback_pages(
            pctx, doc_id, data, filename, text_conversions[doc_id]
        )
        ocr_fallback_by_doc[doc_id] = pages
        ocr_fallback_used[doc_id] = used

    ocr_all_by_doc: dict[str, list[PageText]] = {}
    ocr_all_conv: dict[str, Conversion] = {}
    for doc_id, (data, filename) in pdfs.items():
        conv = await _require_conversion(pctx, data, filename, OCR_ALL)
        ocr_all_conv[doc_id] = conv
        ocr_all_by_doc[doc_id] = _pages_from_text_layer(doc_id, conv)

    layout_conv: dict[str, Conversion] = {}
    for doc_id, (data, filename) in pdfs.items():
        layout_conv[doc_id] = await _require_conversion(pctx, data, filename, LAYOUT)

    resources = IngestResources()

    async def build_fixed(
        variant: VariantId,
        pages_by_doc: Mapping[str, list[PageText]],
        conversions: Sequence[Conversion],
        pages_ocr: int,
        cer_value: float | None = None,
    ) -> None:
        t0 = pctx.clock.monotonic_ms()
        chunks: list[Chunk] = []
        all_pages: list[PageText] = []
        for doc_id, pages in pages_by_doc.items():
            all_pages.extend(pages)
            chunks.extend(_chunk_fixed(pages, count, prefix=f"{variant}:{doc_id}:"))
        chunk_ms = pctx.clock.monotonic_ms() - t0
        headers: set[str] = set()
        for _doc_id, pages in pages_by_doc.items():
            headers |= running_headers(pages)
        facts = _facts(
            pages=all_pages,
            chunks=chunks,
            conversions=list(conversions),
            chunk_ms=chunk_ms,
            pages_ocr=pages_ocr,
            cer_value=cer_value,
            headers=headers,
        )
        # Recompute pages_low_text from text layer (not post-OCR pages).
        low = sum(1 for pages in text_by_doc.values() for p in pages if needs_ocr(p.text))
        facts = facts.model_copy(update={"pages_low_text": low, "pages_total": SUBSET_PAGES})
        store_name = f"{STORE_PREFIX}_{variant}"
        store = await _embed_upsert(pctx, store_name, chunks)
        engines = sorted({c.engine for c in conversions})
        resources.indexes[variant] = VariantIndex(
            store_name=store_name,
            store=store,
            chunk_by_id={c.id: c for c in chunks},
            indexed_chars=_indexed_chars(chunks),
            facts=facts,
            engines=engines,
        )

    # text_layer_fixed
    await build_fixed(
        "text_layer_fixed",
        text_by_doc,
        list(text_conversions.values()),
        pages_ocr=0,
    )

    # ocr_fallback_fixed
    ocr_pages = sum(1 for pages in text_by_doc.values() for p in pages if needs_ocr(p.text))
    await build_fixed(
        "ocr_fallback_fixed",
        ocr_fallback_by_doc,
        [c for used in ocr_fallback_used.values() for c in used],
        pages_ocr=ocr_pages,
    )

    # ocr_all_fixed + CER on born-digital pages
    cer_scores: list[float] = []
    for doc_id, text_pages in text_by_doc.items():
        ocr_pages_list = ocr_all_by_doc[doc_id]
        for tp, op in zip(text_pages, ocr_pages_list, strict=False):
            if len(normalise(tp.text)) >= OCR_MIN_CHARS:
                cer_scores.append(cer(op.text, tp.text))
    cer_mean = sum(cer_scores) / len(cer_scores) if cer_scores else None
    await build_fixed(
        "ocr_all_fixed",
        ocr_all_by_doc,
        list(ocr_all_conv.values()),
        pages_ocr=SUBSET_PAGES,
        cer_value=cer_mean,
    )

    # recursive_overlap (same text as ocr_fallback)
    t0 = pctx.clock.monotonic_ms()
    rec_chunks: list[Chunk] = []
    rec_pages: list[PageText] = []
    for doc_id, pages in ocr_fallback_by_doc.items():
        rec_pages.extend(pages)
        rec_chunks.extend(_chunk_recursive(pages, count, prefix=f"recursive_overlap:{doc_id}:"))
    rec_ms = pctx.clock.monotonic_ms() - t0
    rec_headers: set[str] = set()
    for pages in ocr_fallback_by_doc.values():
        rec_headers |= running_headers(pages)
    rec_facts = _facts(
        pages=rec_pages,
        chunks=rec_chunks,
        conversions=[c for used in ocr_fallback_used.values() for c in used],
        chunk_ms=rec_ms,
        pages_ocr=ocr_pages,
        cer_value=None,
        headers=rec_headers,
    )
    rec_facts = rec_facts.model_copy(
        update={
            "pages_low_text": sum(
                1 for pages in text_by_doc.values() for p in pages if needs_ocr(p.text)
            ),
            "pages_total": SUBSET_PAGES,
        }
    )
    store_name = f"{STORE_PREFIX}_recursive_overlap"
    store = await _embed_upsert(pctx, store_name, rec_chunks)
    resources.indexes["recursive_overlap"] = VariantIndex(
        store_name=store_name,
        store=store,
        chunk_by_id={c.id: c for c in rec_chunks},
        indexed_chars=_indexed_chars(rec_chunks),
        facts=rec_facts,
        engines=sorted({c.engine for used in ocr_fallback_used.values() for c in used}),
    )

    # layout_sections + layout_large
    for variant, max_tokens in (
        ("layout_sections", MAX_TOKENS_LAYOUT),
        ("layout_large", MAX_TOKENS_LARGE),
    ):
        t0 = pctx.clock.monotonic_ms()
        lay_chunks: list[Chunk] = []
        lay_pages: list[PageText] = []
        for doc_id, conv in layout_conv.items():
            items = to_items(
                conv.document if isinstance(conv.document, dict) else {}, doc_id=doc_id
            )
            lay_chunks.extend(
                section_chunks_from_layout(
                    items,
                    count,
                    max_tokens=max_tokens,
                    table_max=TABLE_MAX,
                    id_prefix=f"{variant}:{doc_id}:",
                )
            )
            # Approximate page texts from conversion for facts.
            lay_pages.extend(_pages_from_text_layer(doc_id, conv))
        lay_ms = pctx.clock.monotonic_ms() - t0
        lay_facts = _facts(
            pages=lay_pages,
            chunks=lay_chunks,
            conversions=list(layout_conv.values()),
            chunk_ms=lay_ms,
            pages_ocr=0,  # auto OCR on bitmap regions only; not counted as force-OCR pages
            cer_value=None,
            headers=set(),  # headers dropped by layout chunker
        )
        lay_facts = lay_facts.model_copy(
            update={
                "pages_total": SUBSET_PAGES,
                "pages_low_text": sum(
                    1 for pages in text_by_doc.values() for p in pages if needs_ocr(p.text)
                ),
                "header_chunk_share": 0.0,
            }
        )
        store_name = f"{STORE_PREFIX}_{variant}"
        store = await _embed_upsert(pctx, store_name, lay_chunks)
        resources.indexes[variant] = VariantIndex(
            store_name=store_name,
            store=store,
            chunk_by_id={c.id: c for c in lay_chunks},
            indexed_chars=_indexed_chars(lay_chunks),
            facts=lay_facts,
            engines=sorted({c.engine for c in layout_conv.values()}),
        )

    return resources


def prepare_estimate() -> Sequence[CallEstimate]:
    return [CallEstimate(PREPARE_EMBED_TOKENS, 0, role="embedder")]


def coverage_for(sample: ManualQuery, indexed_chars: Mapping[str, int]) -> float:
    if not sample.gold_pages:
        return 0.0
    covered = sum(
        1 for p in sample.gold_pages if indexed_chars.get(p.key(), 0) >= INDEXED_MIN_CHARS
    )
    return covered / len(sample.gold_pages)
