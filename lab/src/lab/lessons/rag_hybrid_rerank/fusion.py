"""Reciprocal Rank Fusion (pure). Lives here until the shared `lab.retrieval.fusion` (EXT-18)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence


def rrf(rankings: Sequence[Sequence[str]], k: int = 60, top_n: int = 10) -> list[tuple[str, float]]:
    """Each document scores the sum of `1 / (k + rank)` over the rankings it appears in. Ties
    go to the better single rank, then to the id."""
    scores: dict[str, float] = defaultdict(float)
    best: dict[str, int] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] += 1.0 / (k + rank)
            best[doc_id] = min(best.get(doc_id, rank), rank)
    ordered = sorted(scores, key=lambda d: (-scores[d], best[d], d))
    return [(d, scores[d]) for d in ordered[:top_n]]
