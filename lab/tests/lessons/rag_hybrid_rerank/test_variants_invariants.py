from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.fusion import rrf
from lab.lessons.rag_hybrid_rerank.variants import RERANK_DEPTH


def test_top10_after_rerank_is_subset_of_rrf_candidates() -> None:
    """Rerank only reorders the candidate list; it cannot invent new PMIDs."""
    vector = [str(i) for i in range(50)]
    bm25 = [str(i) for i in range(25, 75)]
    candidates = [int(doc) for doc, _ in rrf([vector, bm25], top_n=RERANK_DEPTH)]
    # Simulate a cross-encoder that permutes the list.
    reranked = list(reversed(candidates))[:10]
    assert set(reranked) <= set(candidates)
    assert len(candidates) == RERANK_DEPTH
