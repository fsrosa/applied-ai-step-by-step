"""Lesson `chunking-ocr-ingestion`: text layer → OCR → structure-aware chunking."""

from __future__ import annotations

from lab.lesson_api import LessonModule
from lab.lessons.chunking_ocr_ingestion import documents as documents_mod
from lab.lessons.chunking_ocr_ingestion.dataset import DEFAULT_SAMPLE, ManualQuery, VidoreSource
from lab.lessons.chunking_ocr_ingestion.ingest import IngestResources, prepare, prepare_estimate
from lab.lessons.chunking_ocr_ingestion.metrics import METRICS
from lab.lessons.chunking_ocr_ingestion.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.chunking_ocr_ingestion.scoring import IngestOutput, score
from lab.lessons.chunking_ocr_ingestion.variants import VARIANTS

SOURCE = VidoreSource()

LESSON: LessonModule[ManualQuery, IngestOutput, IngestResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"embedder"}),
    dataset=SOURCE,
    default_sample=DEFAULT_SAMPLE,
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
    documents=documents_mod.documents,
)
