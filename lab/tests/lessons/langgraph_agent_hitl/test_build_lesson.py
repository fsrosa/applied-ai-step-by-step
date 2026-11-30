"""build_lesson validates; claims hold on the recorded fixture."""

from __future__ import annotations

import datetime as dt

from lesson_contract import Lesson
from lesson_contract.rules import lesson_issues

from lab.lessons.langgraph_agent_hitl import LESSON
from lab.lessons.langgraph_agent_hitl.narrative import CLAIMS, TITLE, build_lesson
from tests.lessons.langgraph_agent_hitl.fixtures import recorded_results


def test_lesson_is_registered() -> None:
    from lab.lessons import REGISTRY

    assert REGISTRY[LESSON.id] is LESSON
    assert LESSON.id == "langgraph-agent-hitl"
    assert TITLE == "LangGraph agent with human-in-the-loop"


def test_build_lesson_validates_against_the_contract() -> None:
    results = recorded_results()
    lesson = build_lesson(results)
    assert isinstance(lesson, Lesson)
    issues = lesson_issues(lesson, today=dt.date(2026, 11, 30))
    errors = [i for i in issues if i.is_error]
    assert errors == [], errors
    assert [s.chapter for s in lesson.steps] == [
        "problem",
        "problem",
        "technique",
        "technique",
        "technique",
        "tradeoff",
        "recap",
    ]
    assert lesson.steps[3].body  # approve-writes discloses the scripted reviewer
    assert any("scripted" in p.lower() for p in lesson.steps[3].body)


def test_claims_hold_on_the_recorded_fixture() -> None:
    results = recorded_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description
