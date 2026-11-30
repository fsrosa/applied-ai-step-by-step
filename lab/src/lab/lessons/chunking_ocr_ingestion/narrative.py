"""Lesson assembly: prose, claims and scene facts from measured results (pure)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lesson_contract import Lesson
from lesson_contract.authoring import added, callout, code, removed, step, updated

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.chunking_ocr_ingestion import scenes

LESSON_ID = "chunking-ocr-ingestion"
TITLE = "Chunking and document ingestion with OCR"
SUMMARY = (
    "Turn aircraft maintenance manuals into searchable chunks: text layer, OCR fallback,"
    " structure-aware chunking, and what each choice does to retrieval recall and ingestion time."
)
LAYOUT = {"cols": 6, "rows": 3}
GOALS = [
    "Why ingestion, not the embedding model, caps retrieval quality",
    "When to OCR: per-page fallback vs every page",
    "Structure-aware chunking from a layout model",
    "Chunk size as a trade between recall and context cost",
]
GOAL_STEPS = ["blind-spots", "ocr-fallback", "layout-aware", "chunk-size"]

NOTES = (
    "Underlying documents: US Air Force technical orders, DISTRIBUTION STATEMENT A"
    " (approved for public release; distribution is unlimited).",
    "OCR threshold: pages with fewer than 200 characters in the text layer.",
    "Token counts use tiktoken o200k_base for chunking and the context-tokens metric.",
    "Costs at OpenCode Go list prices (embeddings only; no chat or judge).",
    "Ingest timings from `lab convert` with docling-serve CPU (RapidOCR); embedding excluded.",
)

FIXED_CODE = """\
def fixed_windows(pages: list[PageText], max_tokens: int, count: Counter) -> list[Chunk]:
    chunks, buf, buf_pages = [], [], set()
    for page in pages:
        for token in tokenize(page.text):
            buf.append(token)
            buf_pages.add(page.ref)
            if len(buf) == max_tokens:
                chunks.append(Chunk.of(buf, buf_pages))
                buf, buf_pages = [], set()
    if buf:
        chunks.append(Chunk.of(buf, buf_pages))
    return chunks
"""

OCR_CODE = """\
OCR_MIN_CHARS = 200

async def extract(pdf: Path, converter: DocumentConverter) -> list[PageText]:
    pages = []
    for ref, text in pdf_text_layer(pdf):
        if len(normalise(text)) < OCR_MIN_CHARS:
            text = await converter.ocr_page(pdf, ref.page, preset="rapidocr")
        pages.append(PageText(ref=ref, text=text))
    return pages
"""

RECURSIVE_CODE = """\
def recursive_split(text: str, max_tokens: int, count: Counter) -> list[str]:
    if count(text) <= max_tokens:
        return [text]
    for sep in ("\\n\\n", "\\n", ". ", " ", ""):
        if sep and sep not in text:
            continue
        parts = [p for p in (text.split(sep) if sep else list(text)) if p.strip()]
        if len(parts) <= 1:
            continue
        return merge(parts, sep, max_tokens, count)
    return [text]
"""

LAYOUT_CODE = """\
def section_chunks(items: list[LayoutItem], max_tokens: int, count: Counter) -> list[Chunk]:
    chunks, path, buf = [], [], []
    def flush():
        if buf:
            chunks.append(Chunk.join(" > ".join(path), buf))
            buf.clear()
    for item in items:
        if item.label == "section_header":
            flush()
            path[item.level - 1:] = [item.text]
        elif item.label == "table":
            flush()
            chunks.extend(table_chunks(" > ".join(path), item, count))
        else:
            if buf and count(buf, item) > max_tokens:
                flush()
            buf.append(item)
    flush()
    return chunks
"""


def _m(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _output(record: SampleRecord) -> Mapping[str, Any]:
    raw = record.output
    return raw if isinstance(raw, Mapping) else {}


def _fact(
    results: LessonResults, variant: str, key: str, *, format: str, precision: int = 0
) -> str:
    return la.fmt_diag(results, variant, key, format=format, precision=precision)  # type: ignore[arg-type]


def _facts_from(results: LessonResults, variant: str) -> Mapping[str, Any]:
    record = next(r for r in results.variants[variant].records if r.status == "ok")
    facts = _output(record).get("facts") or {}
    return facts if isinstance(facts, Mapping) else {}


def _scene_facts(results: LessonResults, variant: str, *, miss: bool = False) -> scenes.SceneFacts:
    facts = _facts_from(results, variant)
    record = next(r for r in results.variants[variant].records if r.status == "ok")
    out = _output(record)
    query = str(out.get("query") or "What are the grounding requirements?")
    top = str(out.get("top_text") or "")
    pages = out.get("pages_top5") or []
    hit = f"hit: p. {str(pages[0]).split(':')[-1]}" if pages else "miss"
    if miss:
        hit = "relevant page has no text"
    return scenes.SceneFacts(
        docs=_fact(results, variant, "docs", format="integer"),
        pages_total=_fact(results, variant, "pages_total", format="integer"),
        chunks=_fact(results, variant, "chunks", format="integer"),
        question=la.truncate_payload(query),
        top_hit=la.truncate_payload(top or "top chunk"),
        ocr_excerpt=la.truncate_payload(top or "OCR text"),
        low_text_pages=_fact(results, variant, "pages_low_text", format="integer"),
        header_share=_fact(results, variant, "header_chunk_share", format="percent"),
        pages_ocr=_fact(results, variant, "pages_ocr", format="integer"),
        gold_indexed=_m(results, variant, "gold_pages_indexed"),
        recall=_m(results, variant, "recall_at_5"),
        ingest_per_page=_m(results, variant, "ingest_ms_per_page"),
        context_tokens=_m(results, variant, "context_tokens"),
        heading_path=str(out.get("heading_path") or facts.get("heading_path") or "Fuel > Safety"),
        hit_label=hit,
    )


def _holds(results: LessonResults) -> dict[str, bool]:
    def gpi(v: str) -> float:
        return _rate(results, v, "gold_pages_indexed")

    def ingest(v: str) -> float:
        return _rate(results, v, "ingest_ms_per_page")

    def recall(v: str) -> float:
        return _rate(results, v, "recall_at_5")

    def ctx(v: str) -> float:
        return _rate(results, v, "context_tokens")

    low = _facts_from(results, "text_layer_fixed").get("pages_low_text")
    if low is None:
        low = next(
            (
                r.scores.get("pages_low_text")
                for r in results.variants["text_layer_fixed"].records
                if r.status == "ok"
            ),
            0,
        )
    return {
        # ViDoRe gold pages already have a usable text layer; low-text pages exist elsewhere.
        "C1": float(low or 0) > 0 and gpi("text_layer_fixed") >= 1.0,
        "C2": gpi("ocr_fallback_fixed") <= gpi("text_layer_fixed"),
        "C3": ingest("ocr_fallback_fixed") > ingest("text_layer_fixed"),
        "C4": ingest("ocr_all_fixed") >= 3 * ingest("ocr_fallback_fixed"),
        "C5": recall("layout_sections") > recall("ocr_fallback_fixed"),
        "C6": ctx("layout_large") > ctx("layout_sections"),
    }


CLAIMS = (
    Claim(
        "Low-text pages exist, but relevant pages are already indexed from the text layer",
        lambda r: _holds(r)["C1"],
    ),
    Claim(
        "OCR fallback does not raise gold-page coverage on this set",
        lambda r: _holds(r)["C2"],
    ),
    Claim(
        "OCR fallback costs ingestion time",
        lambda r: _holds(r)["C3"],
    ),
    Claim(
        "OCR on every page is several times slower than fallback",
        lambda r: _holds(r)["C4"],
    ),
    Claim(
        "Layout-aware chunks retrieve better than fixed windows",
        lambda r: _holds(r)["C5"],
    ),
    Claim(
        "Larger sections cost more context per query",
        lambda r: _holds(r)["C6"],
    ),
)


def build_lesson(results: LessonResults) -> Lesson:
    m = _m
    f = _fact
    sf = _scene_facts
    heading = sf(results, "layout_sections").heading_path

    steps = [
        step(
            "text-layer",
            chapter="problem",
            short="Text layer",
            title="Fixed windows over the PDF text layer",
            body=[
                (
                    f'A maintenance crew asks *"{sf(results, "text_layer_fixed").question}"*'
                    f" across {f(results, 'text_layer_fixed', 'docs', format='integer')}"
                    f" Air Force technical orders,"
                    f" {f(results, 'text_layer_fixed', 'pages_total', format='integer')} pages"
                    " in total. The quickest pipeline reads each PDF's embedded text"
                    " layer, cuts it into 400-token windows, embeds them with"
                    " qwen3-embedding-8b and returns the top 5."
                ),
                (
                    f"Recall@5 against the human-verified relevant pages is"
                    f" **{m(results, 'text_layer_fixed', 'recall_at_5')}**, MRR"
                    f" {m(results, 'text_layer_fixed', 'mrr')}. Ingestion is cheap at"
                    f" {m(results, 'text_layer_fixed', 'ingest_ms_per_page')} per page,"
                    f" and each query hands"
                    f" {m(results, 'text_layer_fixed', 'context_tokens')} tokens of"
                    " context to whatever reads it next."
                ),
            ],
            callout=callout(
                "insight",
                "The retriever can only find text that ingestion extracted, and only"
                " in the pieces ingestion cut. Most retrieval quality is decided"
                " before the first embedding call.",
            ),
            changes=[
                added("pypdf text layer per page"),
                added("Fixed 400-token windows"),
                added("qwen3-embedding-8b + pgvector, top 5"),
            ],
            code=code("python", FIXED_CODE, caption="Fixed windows: simple, fast, structure-blind"),
            scene=scenes.text_layer(sf(results, "text_layer_fixed")),
            **la.step_fields(results, "text_layer_fixed"),
        ),
        step(
            "blind-spots",
            chapter="problem",
            short="Blind spots",
            title="What the text layer and fixed windows miss",
            body=[
                (
                    f"**{f(results, 'text_layer_fixed', 'pages_low_text', format='integer')}** of"
                    f" {f(results, 'text_layer_fixed', 'pages_total', format='integer')} pages have"
                    " fewer than 200 characters in their text layer: diagrams, scanned inserts,"
                    " tables stored as images. On this ViDoRe slice the human-labeled relevant"
                    " pages already have a usable text layer, so"
                    f" **{m(results, 'text_layer_fixed', 'gold_pages_indexed')}** of them are"
                    " indexed without OCR."
                ),
                (
                    "The text that is extracted still has two problems. Running headers repeat on"
                    " every page and end up in"
                    f" {f(results, 'text_layer_fixed', 'header_chunk_share', format='percent')} of"
                    " the chunks, and 400-token windows cut numbered procedures mid-step, so one"
                    " instruction lands in two chunks with no heading to say what it belongs to."
                ),
            ],
            callout=callout(
                "warning",
                '"Born-digital" is a per-page property, not a per-document one. Low-text pages can'
                " sit next to gold pages that already extract cleanly — measure coverage on the"
                " pages your queries need.",
            ),
            changes=[
                updated("Same pipeline, ingestion inspected"),
                added("Pages under 200 characters flagged"),
            ],
            scene=scenes.blind_spots(sf(results, "text_layer_fixed", miss=True)),
            **la.step_fields(results, "text_layer_fixed"),
        ),
        step(
            "ocr-fallback",
            chapter="technique",
            short="OCR fallback",
            title="OCR only the pages that need it",
            body=[
                (
                    "Decide per page: if the text layer has fewer than 200 characters, render the"
                    " page and run OCR (Docling with RapidOCR, on CPU)."
                    f" {f(results, 'ocr_fallback_fixed', 'pages_ocr', format='integer')} pages take"
                    " that path; the rest keep their exact born-digital text."
                ),
                (
                    "Gold-page coverage stays"
                    f" **{m(results, 'ocr_fallback_fixed', 'gold_pages_indexed')}** (it was already"
                    f" {m(results, 'text_layer_fixed', 'gold_pages_indexed')} from the text layer),"
                    f" and recall@5 moves only from {m(results, 'text_layer_fixed', 'recall_at_5')}"
                    f" to {m(results, 'ocr_fallback_fixed', 'recall_at_5')} — noise on this set."
                    f" Ingestion slows from {m(results, 'text_layer_fixed', 'ingest_ms_per_page')}"
                    f" to {m(results, 'ocr_fallback_fixed', 'ingest_ms_per_page')} per page,"
                    " averaged over all pages: you pay for OCR even when gold pages did not"
                    " need it."
                ),
            ],
            callout=callout(
                "tip",
                "Route by evidence, not by file type — then check whether the pages your queries"
                " need were already indexed. OCR that does not move gold-page coverage is just"
                " latency.",
            ),
            changes=[
                added("OCR on pages under 200 characters"),
                updated(
                    "Relevant pages indexed"
                    f" {m(results, 'text_layer_fixed', 'gold_pages_indexed')} to"
                    f" {m(results, 'ocr_fallback_fixed', 'gold_pages_indexed')} (no gain)"
                ),
            ],
            code=code("python", OCR_CODE, caption="Per-page OCR fallback"),
            in_production=[
                "In document-processing pipelines built on layout and OCR services, the first big"
                " win was routing: keep the native text where it exists, OCR only pages without a"
                " usable text layer. Running OCR on everything cost more, took longer, and replaced"
                " perfect text with slightly wrong text.",
                "Page-level routing also made failures debuggable. Every chunk carried the"
                " extraction path that produced it, so a bad answer could be traced to an OCR page"
                " in minutes.",
            ],
            scene=scenes.ocr_fallback(sf(results, "ocr_fallback_fixed")),
            **la.step_fields(results, "ocr_fallback_fixed"),
        ),
        step(
            "ocr-everything",
            chapter="tradeoff",
            short="OCR everything",
            title="Why not OCR every page?",
            body=[
                (
                    "Treat the archive as if it were scanned: ignore the text layer and OCR all"
                    f" {f(results, 'ocr_all_fixed', 'pages_total', format='integer')} pages."
                    " Ingestion time goes from"
                    f" {m(results, 'ocr_fallback_fixed', 'ingest_ms_per_page')} to"
                    f" **{m(results, 'ocr_all_fixed', 'ingest_ms_per_page')}** per page."
                ),
                (
                    "On pages that did have a text layer, OCR output differs from it by a character"
                    " error rate of"
                    f" {f(results, 'ocr_all_fixed', 'cer_ocr_vs_text_layer', format='percent')}:"
                    " part numbers, table cells and small print come out slightly wrong. Recall@5"
                    f" is {m(results, 'ocr_all_fixed', 'recall_at_5')}, against"
                    f" {m(results, 'ocr_fallback_fixed', 'recall_at_5')} with the fallback."
                ),
            ],
            callout=callout(
                "warning",
                "OCR is the slowest stage of ingestion and the only one that can corrupt correct"
                " text. Run it where it changes the outcome.",
            ),
            changes=[
                updated("OCR on every page, text layer ignored"),
                updated(
                    "Ingest/page"
                    f" {m(results, 'ocr_fallback_fixed', 'ingest_ms_per_page')} to"
                    f" {m(results, 'ocr_all_fixed', 'ingest_ms_per_page')}"
                ),
            ],
            scene=scenes.ocr_everything(sf(results, "ocr_all_fixed")),
            **la.step_fields(results, "ocr_all_fixed"),
        ),
        step(
            "recursive",
            chapter="technique",
            short="Recursive split",
            title="Split on structure first, with overlap",
            body=[
                (
                    "Back to the fallback text. Instead of cutting every 400 tokens, split on the"
                    " strongest boundary available (blank lines, then line breaks, then sentences)"
                    " and let consecutive chunks share 60 tokens."
                ),
                (
                    f"Recall@5 moves from {m(results, 'ocr_fallback_fixed', 'recall_at_5')} to"
                    f" **{m(results, 'recursive_overlap', 'recall_at_5')}**, MRR from"
                    f" {m(results, 'ocr_fallback_fixed', 'mrr')} to"
                    f" {m(results, 'recursive_overlap', 'mrr')}. Overlap costs index size:"
                    f" {f(results, 'recursive_overlap', 'chunks', format='integer')} chunks instead"
                    f" of {f(results, 'ocr_fallback_fixed', 'chunks', format='integer')}."
                ),
            ],
            callout=callout(
                "tip",
                "Overlap is a patch for bad boundaries. When structure is available, a better"
                " boundary beats a bigger overlap.",
            ),
            changes=[
                updated("Recursive splitter: paragraph, line, sentence"),
                added("60-token overlap"),
            ],
            code=code(
                "python",
                RECURSIVE_CODE,
                caption="Recursive split keeps paragraphs and steps together",
            ),
            scene=scenes.recursive(sf(results, "recursive_overlap")),
            **la.step_fields(results, "recursive_overlap"),
        ),
        step(
            "layout-aware",
            chapter="technique",
            short="Layout-aware",
            title="Chunk by section with a layout model",
            body=[
                (
                    "A layout model (Docling) labels every region of every page: section headers,"
                    " paragraphs, list items, tables, page headers and footers. That turns a flat"
                    " text stream into a document tree. Chunks now start at section headings,"
                    " tables stay whole, running headers are dropped, and every chunk is prefixed"
                    f" with its heading path, e.g. *{heading}*."
                ),
                (
                    f"Recall@5 reaches **{m(results, 'layout_sections', 'recall_at_5')}**"
                    f" (fixed windows on the same pages:"
                    f" {m(results, 'ocr_fallback_fixed', 'recall_at_5')})"
                    f" and MRR {m(results, 'layout_sections', 'mrr')}. The price moves"
                    " to ingestion: layout analysis takes"
                    f" {m(results, 'layout_sections', 'ingest_ms_per_page')} per page"
                    " on CPU."
                ),
            ],
            callout=callout(
                "insight",
                "Heading paths are retrieval features. *Fuel servicing > Emergency procedures >"
                " Shutdown* inside the chunk matches the way people ask, even when the paragraph"
                " itself never repeats those words.",
            ),
            changes=[
                updated("Docling layout analysis replaces pypdf"),
                added("Section chunks with heading path prefix"),
                removed("Running page headers and footers"),
            ],
            code=code("python", LAYOUT_CODE, caption="Section chunking over layout items"),
            in_production=[
                "Layout services that return section headings, tables and reading order changed"
                " retrieval more than any embedding model swap we tried. Prefixing chunks with"
                " their heading path and keeping tables intact fixed most 'the answer is in the"
                " manual but search cannot find it' reports.",
            ],
            scene=scenes.layout_aware(sf(results, "layout_sections")),
            **la.step_fields(results, "layout_sections"),
        ),
        step(
            "chunk-size",
            chapter="tradeoff",
            short="Chunk size",
            title="Bigger sections: more recall, more context to pay for",
            body=[
                (
                    "Allow sections up to 1,200 tokens instead of 400. Each retrieved chunk now"
                    " covers more pages; recall@5 moves from"
                    f" {m(results, 'layout_sections', 'recall_at_5')} to"
                    f" {m(results, 'layout_large', 'recall_at_5')} (no clear gain on this set)."
                ),
                (
                    "Every query now carries"
                    f" **{m(results, 'layout_large', 'context_tokens')}** tokens of context instead"
                    f" of {m(results, 'layout_sections', 'context_tokens')}. Whatever generates the"
                    " answer pays for those tokens on every request, and long chunks dilute the"
                    " passage that matters."
                ),
            ],
            callout=callout(
                "warning",
                "Recall@k across different chunk sizes is not a fair fight: larger chunks see more"
                " pages per slot. Always report context tokens next to recall.",
            ),
            changes=[
                updated("Section cap 400 to 1,200 tokens"),
                updated(
                    "Context tokens"
                    f" {m(results, 'layout_sections', 'context_tokens')} to"
                    f" {m(results, 'layout_large', 'context_tokens')}"
                ),
            ],
            scene=scenes.chunk_size(sf(results, "layout_large")),
            **la.step_fields(results, "layout_large"),
        ),
        step(
            "recap",
            chapter="recap",
            short="Recap",
            title="Recap: fix ingestion before tuning retrieval",
            body=[
                (
                    "Per-page **OCR fallback** did not raise gold-page coverage here"
                    f" ({m(results, 'text_layer_fixed', 'gold_pages_indexed')} →"
                    f" {m(results, 'ocr_fallback_fixed', 'gold_pages_indexed')}): the labeled"
                    " pages already had a text layer. It still costs"
                    f" {m(results, 'ocr_fallback_fixed', 'ingest_ms_per_page')} per page vs"
                    f" {m(results, 'text_layer_fixed', 'ingest_ms_per_page')} without OCR."
                    " **Layout-aware section chunks** raised recall@5"
                    f" from {m(results, 'text_layer_fixed', 'recall_at_5')} to"
                    f" {m(results, 'layout_sections', 'recall_at_5')} with the same embedding model"
                    " and the same search."
                ),
                (
                    "Ingestion got slower"
                    f" ({m(results, 'text_layer_fixed', 'ingest_ms_per_page')} to"
                    f" {m(results, 'layout_sections', 'ingest_ms_per_page')} per page), but it runs"
                    " once per document while retrieval runs on every query. Chunk size is a"
                    " separate decision, measured in context tokens as well as recall."
                ),
            ],
            callout=callout(
                "insight",
                "Version your ingestion like code. Measure OCR on the pages your queries need;"
                " when gold coverage is already full, spend the next hour on chunk structure.",
            ),
            scene=scenes.recap(sf(results, "layout_sections")),
            **la.step_fields(results, "layout_sections"),
        ),
    ]

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "intermediate",
            "minutes": 12,
            "layout": LAYOUT,
            "metrics": results.metrics,
            "goals": [
                {"text": text, "step": sid} for text, sid in zip(GOALS, GOAL_STEPS, strict=True)
            ],
            "steps": steps,
            "provenance": results.provenance,
        }
    )
