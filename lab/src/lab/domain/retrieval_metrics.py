"""Per-query retrieval metrics. An empty relevant set returns `None` (excluded from means)."""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence


def recall_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float | None:
    if not relevant:
        return None
    found = set(retrieved[:k]) & set(relevant)
    return len(found) / len(set(relevant))


def hit_rate_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float | None:
    if not relevant:
        return None
    return 1.0 if set(retrieved[:k]) & set(relevant) else 0.0


def mrr(retrieved: Sequence[str], relevant: Collection[str]) -> float | None:
    if not relevant:
        return None
    wanted = set(relevant)
    for rank, doc in enumerate(retrieved, start=1):
        if doc in wanted:
            return 1 / rank
    return 0.0


def ndcg_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float | None:
    """Binary-relevance nDCG; duplicates in `retrieved` only count once."""
    if not relevant:
        return None
    wanted = set(relevant)
    seen: set[str] = set()
    dcg = 0.0
    for rank, doc in enumerate(retrieved[:k], start=1):
        if doc in wanted and doc not in seen:
            dcg += 1 / math.log2(rank + 1)
        seen.add(doc)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(wanted), k) + 1))
    return dcg / ideal
