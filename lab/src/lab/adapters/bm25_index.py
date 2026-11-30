"""In-process BM25 keyword index (decided: BM25 lives in the lab, pgvector stays plain)."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Any

from lab.ports import Hit, KeywordDoc

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Default tokenizer: splits hyphenated tokens (`IL-6` → `il`, `6`)."""
    return _TOKEN.findall(text.lower())


class Bm25Index:
    """Needs the `retrieval` extra (`rank-bm25`)."""

    def __init__(
        self,
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Callable[[str], list[str]] | None = None,
    ) -> None:
        self._docs: list[KeywordDoc] = []
        self._k1, self._b = k1, b
        self._tokenize = tokenizer or tokenize
        self._bm25: Any = None

    def add(self, docs: Sequence[KeywordDoc]) -> None:
        from rank_bm25 import BM25Okapi

        self._docs.extend(docs)
        self._bm25 = BM25Okapi([self._tokenize(d.text) for d in self._docs], k1=self._k1, b=self._b)

    def search(self, query: str, k: int) -> list[Hit]:
        if self._bm25 is None or k <= 0:
            return []
        scores = self._bm25.get_scores(self._tokenize(query))
        order = sorted(range(len(self._docs)), key=lambda i: (-float(scores[i]), self._docs[i].id))
        return [
            Hit(
                id=self._docs[i].id,
                score=float(scores[i]),
                text=self._docs[i].text,
                metadata=self._docs[i].metadata,
            )
            for i in order[:k]
        ]
