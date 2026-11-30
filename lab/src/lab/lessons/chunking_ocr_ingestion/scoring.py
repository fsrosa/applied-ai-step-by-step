"""Per-query retrieval scores; IngestFacts copied into every sample's scores (pure)."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from pydantic import BaseModel, Field

from lab.lesson_api import Scores
from lab.lessons.chunking_ocr_ingestion.dataset import ManualQuery
from lab.lessons.chunking_ocr_ingestion.pages import PageRef

K_RECALL = 5
K_MRR = 10
INDEXED_MIN_CHARS = 50


class IngestFacts(BaseModel):
    pages_total: int = 0
    pages_low_text: int = 0
    pages_ocr: int = 0
    chunks: int = 0
    mean_chunk_tokens: float = 0.0
    cer_ocr_vs_text_layer: float | None = None
    header_chunk_share: float = 0.0
    docs: int = 0
    ingest_ms_per_page: float = 0.0


class IngestOutput(BaseModel):
    chunk_ids: list[str] = Field(default_factory=list)
    # PageRef.key() values contributed by each of the top-10 chunks (parallel to chunk_ids).
    chunk_pages_top10: list[list[str]] = Field(default_factory=list)
    pages_top5: list[str] = Field(default_factory=list)  # unique-preserving page keys from top 5
    tokens_top5: int = 0
    rank_first_gold: int | None = None  # 1-based; 0 / None → miss
    facts: IngestFacts = Field(default_factory=IngestFacts)
    engines: list[str] = Field(default_factory=list)
    gold_pages_indexed: float = 0.0
    query: str = ""
    top_text: str = ""
    heading_path: str = ""


def page_recall(
    retrieved_pages: Sequence[str], gold: Collection[PageRef], k: int = K_RECALL
) -> float | None:
    """Share of gold pages (capped at k) among pages of the top-k retrieved chunks."""
    if not gold:
        return None
    found = set(retrieved_pages[:k])
    gold_keys = {p.key() for p in gold}
    return len(found & gold_keys) / min(len(gold_keys), k)


def page_mrr(
    chunk_page_sets: Sequence[Collection[str]], gold: Collection[PageRef], k: int = K_MRR
) -> float | None:
    """Reciprocal rank of the first chunk that touches a gold page."""
    if not gold:
        return None
    wanted = {p.key() for p in gold}
    for rank, pages in enumerate(chunk_page_sets[:k], start=1):
        if wanted & set(pages):
            return 1.0 / rank
    return 0.0


def gold_coverage(
    gold: Collection[PageRef], indexed_chars: Mapping[str, int], min_chars: int = INDEXED_MIN_CHARS
) -> float | None:
    if not gold:
        return None
    covered = sum(1 for p in gold if indexed_chars.get(p.key(), 0) >= min_chars)
    return covered / len(gold)


def score(sample: ManualQuery, out: IngestOutput) -> Scores:
    facts = out.facts
    mrr = (
        (0.0 if out.rank_first_gold in (0, None) else 1.0 / out.rank_first_gold)
        if out.rank_first_gold is not None
        else page_mrr(out.chunk_pages_top10, sample.gold_pages)
    )
    return {
        "recall_at_5": page_recall(out.pages_top5, sample.gold_pages),
        "mrr": mrr,
        "gold_pages_indexed": out.gold_pages_indexed,
        "context_tokens": float(out.tokens_top5),
        "ingest_ms_per_page": facts.ingest_ms_per_page,
        "pages_total": float(facts.pages_total),
        "pages_low_text": float(facts.pages_low_text),
        "pages_ocr": float(facts.pages_ocr),
        "chunks": float(facts.chunks),
        "mean_chunk_tokens": float(facts.mean_chunk_tokens),
        "cer_ocr_vs_text_layer": facts.cer_ocr_vs_text_layer,
        "header_chunk_share": float(facts.header_chunk_share),
        "docs": float(facts.docs),
    }
