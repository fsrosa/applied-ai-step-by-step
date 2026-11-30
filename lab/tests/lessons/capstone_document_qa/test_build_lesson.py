from __future__ import annotations

import datetime as dt
import re

from lesson_contract import Lesson
from lesson_contract.authoring import format_value
from lesson_contract.rules import lesson_issues

from lab import authoring as la
from lab.lessons.capstone_document_qa import LESSON
from lab.lessons.capstone_document_qa.narrative import (
    CLAIMS,
    TITLE,
    _facts,
    _scene_facts,
    build_lesson,
)
from tests.lessons.capstone_document_qa.fixtures import recorded_results

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])(?:\$\d+(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|"
    r"\d+(?:\.\d+)?\s?(?:ms|s)\b|\d+(?:\.\d+)?%?)(?![A-Za-z0-9])"
)


def _allowed_tokens(results) -> set[str]:  # type: ignore[no-untyped-def]
    allowed: set[str] = set()
    for variant_id, variant in results.variants.items():
        for metric_id, value in variant.metrics.items():
            allowed.add(la.fmt_metric(results, variant_id, metric_id))
            allowed.add(format_value(value, results.metric(metric_id)))
        for key in (
            "answered_unanswerable",
            "abstained_answerable",
            "evidence_in_context",
            "gated",
            "invalid_citation",
            "failure_retrieval",
            "failure_generation",
        ):
            allowed.add(la.fmt_diag(results, variant_id, key, format="percent"))
    facts = _facts(results)
    sf = _scene_facts(results)
    allowed.update(
        {
            str(facts.papers),
            sf.sample_size,
            sf.tau,
            sf.tau_strict,
            # Structural constants in prose / entity sublabels (not measured chips).
            "1",
            "2",
            "3",
            "5",
            "6",
            "30",
            "90",
            "90%",
            "85",
            "400",
            "450",
            "1,000",
            "1,024",
        }
    )
    cores: set[str] = set()
    for token in allowed:
        cores.add(token)
        stripped = (
            token.removesuffix(" ms")
            .removesuffix(" s")
            .removesuffix("%")
            .removesuffix(" calls")
            .removeprefix("$")
        )
        cores.add(stripped)
        cores.add(token.replace(",", ""))
        cores.add(stripped.replace(",", ""))
    return cores


def test_lesson_is_registered() -> None:
    from lab.lessons import REGISTRY

    assert REGISTRY[LESSON.id] is LESSON
    assert LESSON.id == "capstone-document-qa"
    assert TITLE == "Capstone: document Q&A, end to end"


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
        "technique",
        "technique",
        "tradeoff",
        "technique",
        "recap",
    ]


def test_claims_hold_on_the_recorded_fixture() -> None:
    results = recorded_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_prose_and_badge_numbers_trace_back_to_results() -> None:
    results = recorded_results()
    lesson = build_lesson(results)
    allowed = _allowed_tokens(results)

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
            if token not in allowed and token.replace(",", "") not in allowed:
                unknown.append(f"{token!r} in {text[:80]!r}")
    assert unknown == [], unknown
