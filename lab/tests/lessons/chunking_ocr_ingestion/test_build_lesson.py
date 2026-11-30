from __future__ import annotations

import datetime as dt
import re

from lesson_contract import Lesson
from lesson_contract.authoring import format_value
from lesson_contract.rules import lesson_issues

from lab import authoring as la
from lab.lessons.chunking_ocr_ingestion import LESSON
from lab.lessons.chunking_ocr_ingestion.narrative import CLAIMS, TITLE, build_lesson
from tests.lessons.chunking_ocr_ingestion.fixtures import recorded_results

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])(?:\$\d+(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|"
    r"\d+(?:\.\d+)?\s?(?:ms|s)\b|\d+(?:\.\d+)?%?)(?![A-Za-z0-9])"
)


def test_lesson_is_registered() -> None:
    from lab.lessons import REGISTRY

    assert REGISTRY[LESSON.id] is LESSON
    assert LESSON.id == "chunking-ocr-ingestion"
    assert TITLE == "Chunking and document ingestion with OCR"


def test_build_lesson_validates_against_the_contract() -> None:
    results = recorded_results()
    lesson = build_lesson(results)
    assert isinstance(lesson, Lesson)
    issues = lesson_issues(lesson, today=dt.date(2026, 11, 30))
    errors = [i for i in issues if i.is_error]
    assert errors == [], errors
    assert lesson.provenance == results.provenance
    assert [s.chapter for s in lesson.steps] == [
        "problem",
        "problem",
        "technique",
        "tradeoff",
        "technique",
        "technique",
        "tradeoff",
        "recap",
    ]


def test_claims_hold_on_the_recorded_fixture() -> None:
    results = recorded_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_prose_and_badge_numbers_trace_back_to_results() -> None:
    results = recorded_results()
    lesson = build_lesson(results)
    allowed: set[str] = set()
    for variant_id, variant in results.variants.items():
        for metric_id, value in variant.metrics.items():
            allowed.add(la.fmt_metric(results, variant_id, metric_id))
            allowed.add(format_value(value, results.metric(metric_id)))
        for key, fmt in (
            ("docs", "integer"),
            ("pages_total", "integer"),
            ("pages_low_text", "integer"),
            ("pages_ocr", "integer"),
            ("chunks", "integer"),
            ("header_chunk_share", "percent"),
            ("cer_ocr_vs_text_layer", "percent"),
        ):
            allowed.add(la.fmt_diag(results, variant_id, key, format=fmt))  # type: ignore[arg-type]
    allowed.update({"1", "2", "3", "5", "9", "60", "200", "400", "1,200", "1,024"})
    cores: set[str] = set()
    for token in allowed:
        cores.add(token)
        bare = (
            token.removesuffix(" ms")
            .removesuffix(" s")
            .removesuffix(" tokens")
            .removesuffix("%")
            .removeprefix("$")
        )
        cores.add(bare)
        cores.add(bare.replace(",", ""))
        cores.add(token.replace(",", ""))

    texts: list[str] = []
    for step in lesson.steps:
        texts.extend(step.body)
        if step.callout:
            texts.append(step.callout.text)
        for change in step.changes:
            texts.append(change.text)
        for entity in step.scene.entities:
            texts.extend(b.text for b in entity.badges)
            if entity.sublabel:
                texts.append(entity.sublabel)

    unknown: list[str] = []
    for text in texts:
        for match in _NUMBER.findall(text):
            token = match.strip()
            if token not in cores and token.replace(",", "") not in cores:
                unknown.append(f"{token!r} in {text[:80]!r}")
    assert unknown == [], unknown
