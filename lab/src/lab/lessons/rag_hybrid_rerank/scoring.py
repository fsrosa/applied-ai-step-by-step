"""Per-question retrieval scores and the sample score (pure)."""

from __future__ import annotations

from collections.abc import Collection, Sequence

from pydantic import BaseModel, Field

from lab.lesson_api import Scores
from lab.lessons.rag_hybrid_rerank.dataset import BioAsqSample

K = 10


class RagOutput(BaseModel):
    question: str
    retrieved: list[int]  # final top-10 PMIDs, best first
    context_ids: list[int] = Field(default_factory=list)  # the PMIDs sent to the generator
    top_text: str = ""  # opening of the rank-1 abstract, for scene payloads
    rare_terms: list[str] = Field(default_factory=list)
    answer: str | None = None
    eval: dict[str, float | None] = Field(default_factory=dict)
    corpus_size: int = 0


def capped_recall(retrieved: Sequence[int], relevant: Collection[int], k: int = K) -> float | None:
    """Share of relevant documents in the top k, out of at most k (BEIR-style R_cap@k)."""
    if not relevant:
        return None
    found = len(set(retrieved[:k]) & set(relevant))
    return found / min(len(set(relevant)), k)


def mrr_at(retrieved: Sequence[int], relevant: Collection[int], k: int = K) -> float | None:
    if not relevant:
        return None
    wanted = set(relevant)
    for rank, doc in enumerate(retrieved[:k], start=1):
        if doc in wanted:
            return 1 / rank
    return 0.0


def score(sample: BioAsqSample, out: RagOutput) -> Scores:
    return {
        "recall_at_10": capped_recall(out.retrieved, sample.relevant_ids),
        "mrr": mrr_at(out.retrieved, sample.relevant_ids),
        "has_rare_term": bool(out.rare_terms),
        "faithfulness": out.eval.get("faithfulness"),
        "answer_correctness": out.eval.get("answer_correctness"),
    }
