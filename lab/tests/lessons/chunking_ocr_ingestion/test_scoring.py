from __future__ import annotations

from lab.lessons.chunking_ocr_ingestion.dataset import ManualQuery
from lab.lessons.chunking_ocr_ingestion.pages import PageRef
from lab.lessons.chunking_ocr_ingestion.scoring import (
    IngestFacts,
    IngestOutput,
    gold_coverage,
    page_mrr,
    page_recall,
    score,
)


def test_recall_counts_a_relevant_page_once_even_if_several_chunks_hit_it() -> None:
    gold = frozenset({PageRef("d", 0), PageRef("d", 1), PageRef("d", 2)})
    # top-5 page list may list page 0 twice from two chunks — set intersection still once
    pages = ["d:0", "d:0", "d:9", "d:8", "d:7"]
    assert page_recall(pages, gold, k=5) == 1 / 3


def test_mrr_uses_first_chunk_with_a_gold_page() -> None:
    gold = frozenset({PageRef("d", 2)})
    chunk_pages = [["d:0"], ["d:1"], ["d:2", "d:3"]]
    assert page_mrr(chunk_pages, gold) == 1 / 3


def test_gold_coverage_requires_fifty_characters() -> None:
    gold = frozenset({PageRef("d", 0), PageRef("d", 1)})
    indexed = {"d:0": 50, "d:1": 49}
    assert gold_coverage(gold, indexed) == 0.5


def test_score_copies_ingest_facts_into_every_record() -> None:
    sample = ManualQuery(
        id="1",
        query="grounding?",
        gold_pages=frozenset({PageRef("d", 0)}),
    )
    facts = IngestFacts(
        pages_total=10,
        pages_low_text=2,
        pages_ocr=2,
        chunks=40,
        mean_chunk_tokens=100.0,
        header_chunk_share=0.5,
        docs=3,
        ingest_ms_per_page=25.0,
    )
    out = IngestOutput(
        pages_top5=["d:0"],
        chunk_pages_top10=[["d:0"]],
        tokens_top5=120,
        rank_first_gold=1,
        facts=facts,
        gold_pages_indexed=1.0,
        engines=["pypdf 1"],
    )
    scores = score(sample, out)
    assert scores["ingest_ms_per_page"] == 25.0
    assert scores["pages_ocr"] == 2.0
    assert scores["recall_at_5"] == 1.0
    assert scores["mrr"] == 1.0
