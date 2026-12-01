"""Lesson `capstone-document-qa`: PDF → hybrid retrieval → cited answers → guardrails."""

from __future__ import annotations

from lab.lesson_api import LessonModule
from lab.lessons.capstone_document_qa.dataset import SOURCE, PaperQuestion
from lab.lessons.capstone_document_qa.documents import documents
from lab.lessons.capstone_document_qa.fake import fake_responder
from lab.lessons.capstone_document_qa.metrics import METRICS
from lab.lessons.capstone_document_qa.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.capstone_document_qa.prepare import CapstoneResources, prepare, prepare_estimate
from lab.lessons.capstone_document_qa.scoring import QaOutput, score
from lab.lessons.capstone_document_qa.variants import VARIANTS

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
