from __future__ import annotations

from lab.lessons.chunking_ocr_ingestion.dataset import (
    BASE_DOC_IDS,
    SUBSET_DOC_IDS,
    corpus_id_mapping,
    eligible_queries,
    extend_subset,
    qrels_by_query,
    rank_extension_candidates,
    read_parquet,
)
from lab.lessons.chunking_ocr_ingestion.pages import PageRef
from tests.lessons.chunking_ocr_ingestion.fixtures import DATASET_DIR


def test_eligible_queries_require_all_relevant_pages_in_the_subset() -> None:
    queries = read_parquet(DATASET_DIR / "queries.parquet")
    qrels = qrels_by_query(read_parquet(DATASET_DIR / "qrels.parquet"))
    mapping = corpus_id_mapping(read_parquet(DATASET_DIR / "corpus_map.parquet"))
    # Only AFD doc in the fixture mapping.
    ok = eligible_queries(queries, qrels, mapping, ["AFD-091005-062"])
    assert len(ok) == 1
    assert ok[0].gold_pages == frozenset(
        {PageRef("AFD-091005-062", 0), PageRef("AFD-091005-062", 1)}
    )
    # Restricting the subset to an unrelated doc drops the query.
    assert eligible_queries(queries, qrels, mapping, ["TO_34-1-3"]) == []


def test_subset_constant_includes_the_base_nine_documents() -> None:
    assert tuple(SUBSET_DOC_IDS) == BASE_DOC_IDS
    assert "AFD-091005-062" in SUBSET_DOC_IDS


def test_subset_extension_rule_respects_page_budget() -> None:
    ranked = rank_extension_candidates(
        [
            ("Z_doc", 200, 5),
            ("A_doc", 100, 5),
            ("B_doc", 50, 2),
        ]
    )
    assert [d for d, _, _ in ranked] == ["A_doc", "Z_doc", "B_doc"]
    # Base set is 492 pages; 400 more fits under 900, 500 does not.
    extended = extend_subset(
        base_docs=BASE_DOC_IDS,
        other_docs=[("extra", 400, 3)],
        max_pages=900,
    )
    assert "extra" in extended
    too_big = extend_subset(
        base_docs=BASE_DOC_IDS,
        other_docs=[("huge", 500, 3)],
        max_pages=900,
    )
    assert "huge" not in too_big
