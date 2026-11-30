from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.fusion import rrf


def test_rrf_ranks_a_document_found_by_both_retrievers_above_one_found_by_either_alone() -> None:
    fused = rrf([["a", "b", "c"], ["a", "d", "e"]], k=60, top_n=5)
    ids = [doc for doc, _ in fused]
    assert ids[0] == "a"
    assert ids.index("b") < ids.index("d") or fused[ids.index("b")][1] >= fused[ids.index("d")][1]


def test_rrf_is_stable_for_ties() -> None:
    # Same RRF score for "b" and "c" when each appears only at rank 2 in one list;
    # tie-break prefers the better single rank (both rank 2), then id order.
    first = rrf([["a", "b"], ["a", "c"]], k=60, top_n=3)
    second = rrf([["a", "c"], ["a", "b"]], k=60, top_n=3)
    assert first == second
    assert [d for d, _ in first] == ["a", "b", "c"]
