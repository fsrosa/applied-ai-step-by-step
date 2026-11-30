"""Six ingestion variants; retrieval is identical (embed + exact cosine top-k)."""

from __future__ import annotations

from collections.abc import Sequence

from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.chunking_ocr_ingestion.dataset import ManualQuery
from lab.lessons.chunking_ocr_ingestion.ingest import IngestResources, coverage_for
from lab.lessons.chunking_ocr_ingestion.scoring import IngestOutput

K_MRR = 10
K_CONTEXT = 5
QUERY_TOKENS = 30
TOP_TEXT_CHARS = 160

COMMON = {
    "k": K_MRR,
    "ocr_threshold_chars": 200,
    "tokenizer": "o200k_base",
    "embed_dim": 1024,
}


async def _run(
    sample: ManualQuery, ctx: RunContext, resources: IngestResources, variant_id: str
) -> IngestOutput:
    index = resources.indexes[variant_id]
    [vector] = (await ctx.embedder.embed([sample.query])).vectors
    hits = await index.store.search(vector, K_MRR)
    chunk_pages: list[list[str]] = []
    pages_top5: list[str] = []
    tokens_top5 = 0
    rank_first: int | None = 0
    gold = {p.key() for p in sample.gold_pages}
    top_text = ""
    heading_path = ""
    for rank, hit in enumerate(hits, start=1):
        meta_pages = hit.metadata.get("pages") if hit.metadata else None
        pages = [str(p) for p in meta_pages] if isinstance(meta_pages, list) else []
        if not pages:
            chunk = index.chunk_by_id.get(hit.id)
            pages = [p.key() for p in chunk.pages] if chunk else []
        chunk_pages.append(pages)
        if rank <= K_CONTEXT:
            for key in pages:
                if key not in pages_top5:
                    pages_top5.append(key)
            tokens = hit.metadata.get("tokens") if hit.metadata else None
            if isinstance(tokens, int):
                tokens_top5 += tokens
            elif hit.id in index.chunk_by_id:
                tokens_top5 += index.chunk_by_id[hit.id].tokens
        if rank_first == 0 and gold & set(pages):
            rank_first = rank
        if rank == 1:
            top_text = (hit.text or "")[:TOP_TEXT_CHARS]
            if "\n" in top_text:
                heading_path = top_text.split("\n", 1)[0][:80]
    return IngestOutput(
        chunk_ids=[h.id for h in hits],
        chunk_pages_top10=chunk_pages,
        pages_top5=pages_top5,
        tokens_top5=tokens_top5,
        rank_first_gold=rank_first,
        facts=index.facts,
        engines=list(index.engines),
        gold_pages_indexed=coverage_for(sample, index.indexed_chars),
        query=sample.query,
        top_text=top_text,
        heading_path=heading_path,
    )


def _variant(
    variant_id: str,
    *,
    extractor: str,
    chunker: str,
    max_tokens: int,
    overlap: int = 0,
) -> FnVariant[ManualQuery, IngestOutput, IngestResources]:
    async def run(sample: ManualQuery, ctx: RunContext, resources: IngestResources) -> IngestOutput:
        return await _run(sample, ctx, resources, variant_id)

    return FnVariant(
        id=variant_id,
        version="1",
        output_type=IngestOutput,
        params={
            **COMMON,
            "extractor": extractor,
            "chunker": chunker,
            "max_tokens": max_tokens,
            "overlap": overlap,
        },
        fn=run,
        estimate_fn=lambda _s: [CallEstimate(QUERY_TOKENS, 0, role="embedder")],
    )


VARIANTS: Sequence[FnVariant[ManualQuery, IngestOutput, IngestResources]] = (
    _variant(
        "text_layer_fixed",
        extractor="pypdf",
        chunker="fixed",
        max_tokens=400,
    ),
    _variant(
        "ocr_fallback_fixed",
        extractor="pypdf+ocr_fallback",
        chunker="fixed",
        max_tokens=400,
    ),
    _variant(
        "ocr_all_fixed",
        extractor="docling_ocr_force",
        chunker="fixed",
        max_tokens=400,
    ),
    _variant(
        "recursive_overlap",
        extractor="pypdf+ocr_fallback",
        chunker="recursive",
        max_tokens=400,
        overlap=60,
    ),
    _variant(
        "layout_sections",
        extractor="docling_layout",
        chunker="sections",
        max_tokens=400,
    ),
    _variant(
        "layout_large",
        extractor="docling_layout",
        chunker="sections",
        max_tokens=1_200,
    ),
)
