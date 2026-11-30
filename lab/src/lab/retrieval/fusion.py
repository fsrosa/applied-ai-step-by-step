"""Reciprocal rank fusion (EXT-18)."""

from __future__ import annotations

from collections.abc import Sequence


def rrf(
    rankings: Sequence[Sequence[str]], *, k: int = 60, top: int | None = None
) -> list[tuple[str, float]]:
    """Fuse ranked id lists. Score is Σ 1/(k + rank); ties keep first appearance order."""
    scores: dict[str, float] = {}
    order: list[str] = []
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            if doc_id not in scores:
                order.append(doc_id)
                scores[doc_id] = 0.0
            scores[doc_id] += 1.0 / (k + rank)
    ranked = sorted(order, key=lambda i: (-scores[i], order.index(i)))
    if top is not None:
        ranked = ranked[:top]
    return [(i, scores[i]) for i in ranked]
