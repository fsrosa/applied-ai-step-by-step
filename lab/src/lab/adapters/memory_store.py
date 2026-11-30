"""In-memory cosine vector store (tests and small indexes such as a tool catalog)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from lab.domain.types import JSON
from lab.ports import Hit, VectorItem


class InMemoryVectorStore:
    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions
        self._items: dict[str, VectorItem] = {}

    async def upsert(self, items: Sequence[VectorItem]) -> None:
        for item in items:
            if len(item.vector) != self.dimensions:
                got = len(item.vector)
                raise ValueError(f"'{item.id}' has {got} dims, expected {self.dimensions}")
            self._items[item.id] = item

    async def search(
        self, vector: Sequence[float], k: int, where: Mapping[str, JSON] | None = None
    ) -> list[Hit]:
        candidates = [
            i
            for i in self._items.values()
            if not where or all(i.metadata.get(key) == value for key, value in where.items())
        ]
        if not candidates or k <= 0:
            return []
        matrix = np.asarray([i.vector for i in candidates], dtype=float)
        query = np.asarray(vector, dtype=float)
        norms = np.linalg.norm(matrix, axis=1) * (np.linalg.norm(query) or 1.0)
        scores = matrix @ query / np.where(norms == 0, 1.0, norms)
        order = sorted(range(len(candidates)), key=lambda j: (-float(scores[j]), candidates[j].id))
        return [
            Hit(
                id=candidates[j].id,
                score=float(scores[j]),
                text=candidates[j].text,
                metadata=candidates[j].metadata,
            )
            for j in order[:k]
        ]
