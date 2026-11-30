"""Lesson `capstone-document-qa`: PDF → hybrid retrieval → cited answers → guardrails."""

from __future__ import annotations

import json
import re

from lab.lesson_api import ChatRequest, FakeReply, LessonModule
from lab.lessons.capstone_document_qa.dataset import SOURCE, PaperQuestion
from lab.lessons.capstone_document_qa.documents import documents
from lab.lessons.capstone_document_qa.metrics import METRICS
from lab.lessons.capstone_document_qa.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.capstone_document_qa.prepare import CapstoneResources, prepare, prepare_estimate
from lab.lessons.capstone_document_qa.scoring import QaOutput, score
from lab.lessons.capstone_document_qa.variants import VARIANTS


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Plausible free-text / cited JSON and minimal judge replies for `--fake`."""
    if req.role == "judge":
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
    fmt = req.response_format
    is_schema = isinstance(fmt, dict) and fmt.get("type") == "json_schema"
    if is_schema:
        # Prefer abstaining when the prompt says the excerpts do not contain the answer,
        # otherwise cite C1 with a short extractive-looking reply.
        if re.search(r"failed validation|unknown citation", text, re.I):
            return json.dumps({"answerable": False, "answer": "", "citations": []})
        match = re.search(r"Question:\s*(.+?)(?:\n\nExcerpts:|$)", text, re.S)
        question = (match.group(1).strip() if match else "the question")[:80]
        return json.dumps(
            {
                "answerable": True,
                "answer": f"Based on the excerpts, the paper addresses: {question}.",
                "citations": ["C1"],
            }
        )
    match = re.search(r"Question:\s*(.+?)(?:\n\nExcerpts:|$)", text, re.S)
    question = (match.group(1).strip() if match else "the question")[:80]
    return (
        f"Based on the provided excerpts, the evidence related to {question} is limited."
        " The paper discusses related methods but does not fully settle the answer."
    )


LESSON: LessonModule[PaperQuestion, QaOutput, CapstoneResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator", "embedder", "reranker", "judge"}),
    dataset=SOURCE,
    default_sample=80,
    sample_seed=20261130,
    stratify=True,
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
    documents=documents,
)
