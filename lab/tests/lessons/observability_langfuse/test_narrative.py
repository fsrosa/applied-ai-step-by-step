"""Claims and build_lesson against a synthetic results fixture."""

from __future__ import annotations

import datetime as dt

from lesson_contract import lesson_issues
from lesson_contract.issues import errors as issue_errors

from lab.lessons import REGISTRY
from lab.lessons.observability_langfuse import LESSON
from lab.lessons.observability_langfuse.narrative import CLAIMS, build_lesson
from tests.lessons.observability_langfuse.synthetic import synthetic_results


def test_lesson_is_registered() -> None:
    assert REGISTRY[LESSON.id] is LESSON


def test_build_lesson_validates() -> None:
    lesson = build_lesson(synthetic_results())
    found = issue_errors(lesson_issues(lesson, dt.date(2026, 11, 30)))
    assert found == [], [i.message for i in found]
    assert lesson.id == "observability-langfuse"
    assert len(lesson.steps) == 7
    assert lesson.steps[0].id == "incident"
    assert lesson.steps[-1].chapter == "recap"
    # Recap is unmeasured.
    assert all(v is None for v in lesson.steps[-1].metrics.values())


def test_every_claim_holds() -> None:
    results = synthetic_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_prose_discloses_version_pinning() -> None:
    lesson = build_lesson(synthetic_results())
    notes = lesson.provenance.notes or ""
    assert "pins prompt versions" in notes.lower() or "pin" in notes.lower()
    recap = " ".join(lesson.steps[-1].body)
    assert "pins prompt versions" in recap.lower() or "pin" in recap.lower()
