from __future__ import annotations

import datetime as dt
import re

from lesson_contract import Lesson
from lesson_contract.authoring import format_value
from lesson_contract.rules import lesson_issues

from lab import authoring as la
from lab.lessons.rag_hybrid_rerank import LESSON
from lab.lessons.rag_hybrid_rerank.narrative import CLAIMS, TITLE, _scene_facts, build_lesson
from lab.lessons.rag_hybrid_rerank.slices import is_common, is_rare, rare_share, slice_mean
from tests.lessons.rag_hybrid_rerank.fixtures import recorded_results

_NUMBER = re.compile(
    r"(?<![A-Za-z0-9])(?:\$\d+(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?%?|"
    r"\d+(?:\.\d+)?\s?(?:ms|s)\b|\d+(?:\.\d+)?%?)(?![A-Za-z0-9])"
)


def _allowed_tokens(results) -> set[str]:  # type: ignore[no-untyped-def]
    allowed: set[str] = set()
    for variant_id, variant in results.variants.items():
        for metric_id, value in variant.metrics.items():
            formatted = la.fmt_metric(results, variant_id, metric_id)
            allowed.add(formatted)
            allowed.add(format_value(value, results.metric(metric_id)))
        for predicate in (is_rare, is_common):
            for metric_id in ("recall_at_10", "mrr"):
                sliced = slice_mean(variant.records, metric_id, predicate)
                allowed.add(format_value(sliced, results.metric(metric_id)))
        share = rare_share(variant.records)
        allowed.add(format_value(share, results.metric("recall_at_10")))
    facts = _scene_facts(results)
    allowed.add(facts.corpus)
    allowed.update(re.findall(r"\d+", facts.top_hit + " " + facts.gap_bm25_hit))
    # Narrative structural constants (k, depths, RRF k, embedding dims, IL-6 tip).
    allowed.update({"1", "2", "3", "5", "6", "10", "30", "50", "60", "100", "1,024", "31"})
    # Expand cores so "900 ms" also covers a bare "900" match from a greedy scan.
    cores: set[str] = set()
    for token in allowed:
        cores.add(token)
        cores.add(token.removesuffix(" ms").removesuffix(" s").removesuffix("%").removeprefix("$"))
        cores.add(token.replace(",", ""))
    return cores


def test_lesson_is_registered() -> None:
    from lab.lessons import REGISTRY

    assert REGISTRY[LESSON.id] is LESSON
    assert LESSON.id == "rag-hybrid-rerank"
    assert TITLE == "RAG: naive to hybrid to rerank"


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
            if token not in allowed and token.replace(" ", "") not in allowed:
                unknown.append(f"{token!r} in {text[:80]!r}")
    assert unknown == [], unknown
