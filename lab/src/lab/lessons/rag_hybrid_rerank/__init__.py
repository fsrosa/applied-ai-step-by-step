"""Lesson `rag-hybrid-rerank`: naive vector → BM25 → hybrid RRF → cross-encoder rerank."""

from __future__ import annotations

import json
import re

from lab.lesson_api import ChatRequest, FakeReply, LessonModule
from lab.lessons.rag_hybrid_rerank.dataset import BioAsqSample, BioAsqSource
from lab.lessons.rag_hybrid_rerank.metrics import METRICS
from lab.lessons.rag_hybrid_rerank.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.rag_hybrid_rerank.prepare import RagResources, prepare, prepare_estimate
from lab.lessons.rag_hybrid_rerank.scoring import RagOutput, score
from lab.lessons.rag_hybrid_rerank.variants import VARIANTS

SOURCE = BioAsqSource()


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Plausible generator answers and minimal judge JSON for `--fake` previews."""
    if req.role == "judge":
        # Ragas instructor prompts expect structured JSON; empty objects fail soft into None scores.
        return json.dumps(
            {
                "statements": [],
                "verdicts": [],
                "claims": [],
                "tp": [],
                "fp": [],
                "fn": [],
            }
        )
    text = " ".join(m.content or "" for m in req.messages)
    match = re.search(r"Question:\s*(.+?)(?:\n\nAbstracts:|$)", text, re.S)
    question = (match.group(1).strip() if match else "the question")[:80]
    return (
        f"Based on the provided abstracts, the evidence related to {question} is limited."
        " The abstracts do not fully settle the answer."
    )


LESSON: LessonModule[BioAsqSample, RagOutput, RagResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator", "embedder", "reranker", "judge"}),
    dataset=SOURCE,
    default_sample=60,
    sample_seed=20261130,
    stratify=False,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    prepare_version="1",
    prepare_estimate=prepare_estimate,
    notes=NOTES,
    fake_responder=fake_responder,
)
