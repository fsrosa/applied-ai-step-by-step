from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.slices import (
    is_rare,
    lexical_gap_example,
    rare_share,
    slice_mean,
)
from tests.lessons.rag_hybrid_rerank.fixtures import recorded_results


def test_slice_mean_and_rare_share() -> None:
    results = recorded_results()
    records = results.variants["vector_only"].records
    rare = slice_mean(records, "recall_at_10", is_rare)
    common = slice_mean(records, "recall_at_10", lambda r: not is_rare(r))
    assert rare is not None and common is not None
    assert rare < common
    assert rare_share(records) == 0.5


def test_lexical_gap_example_is_seeded_and_deterministic() -> None:
    results = recorded_results()
    first = lexical_gap_example(results)
    second = lexical_gap_example(results)
    assert first is not None and second is not None
    assert first[0].sample_id == second[0].sample_id == "168"
    assert first[0].scores["recall_at_10"] == 0
    assert (first[1].scores["recall_at_10"] or 0) > 0
