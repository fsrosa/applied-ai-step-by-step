"""Authoring helpers produce exactly the models a lab author would otherwise write by hand."""

from __future__ import annotations

import pytest
from conftest import TODAY
from pydantic import ValidationError

from lesson_contract import Lesson
from lesson_contract.authoring import (
    added,
    badge,
    callout,
    code,
    entity,
    evolve,
    flow,
    group,
    link,
    measured,
    scene,
    sequence,
    step,
)


@pytest.fixture
def example(fixture_text: str) -> Lesson:
    return Lesson.model_validate_json(fixture_text, context={"today": TODAY})


def test_helpers_rebuild_the_first_example_scene(example: Lesson) -> None:
    built = scene(
        entities=[
            entity("user", "client", "User", 0, 1),
            entity("app", "service", "App", 2, 1, sublabel="FastAPI", status="active"),
            entity("llm", "llm", "LLM", 4, 1, sublabel="via LiteLLM", status="active"),
            entity(
                "validator",
                "validator",
                "json.loads",
                2,
                0,
                status="error",
                badges=[badge("12% fail", "bad")],
            ),
            entity("tool", "tool", "search_flights", 2, 2, status="muted"),
        ],
        links=[
            link("user", "app", arrow="both"),
            link("app", "llm", arrow="both"),
            link("app", "validator", label="parse"),
            link("app", "tool", style="muted"),
        ],
        flows=sequence(
            flow("ask", "user", "app", payload="Cheapest flight LIS to BER on Friday?"),
            flow("prompt", "app", "llm", label="reply only with JSON"),
            flow(
                "answer",
                "llm",
                "app",
                kind="response",
                payload='Sure! Here is the JSON you asked for: {"origin": "LIS", …',
            ),
            flow("parse", "app", "validator", kind="error", label="JSONDecodeError"),
        ),
    )
    assert built == example.steps[0].scene


def test_helpers_rebuild_a_full_example_step(example: Lesson) -> None:
    original = example.steps[0]
    built = step(
        original.id,
        short=original.short,
        chapter="problem",
        title=original.title,
        body=original.body,
        callout=callout("insight", original.callout.text if original.callout else ""),
        changes=[added("System prompt asks for JSON"), added("json.loads on the raw response")],
        code=code(
            "python", original.code.source if original.code else "", "Prompt-only extraction"
        ),
        metrics=original.metrics,
        measurement=measured("prompt_only", 200),
        scene=original.scene,
    )
    assert built == original


def test_a_single_paragraph_needs_no_list() -> None:
    s = step(
        "intro",
        short="Intro",
        chapter="problem",
        title="Intro",
        body="One paragraph.",
        in_production="One note.",
        metrics={},
        scene=scene(entities=[]),
    )
    assert s.body == ["One paragraph."]
    assert s.in_production == ["One note."]


def test_sequence_plays_beats_in_order_and_groups_play_together() -> None:
    flows = sequence(
        flow("ask", "user", "app"),
        (flow("bm25", "app", "bm25"), flow("vector", "app", "vectors")),
        flow("fuse", "app", "rrf"),
        start=2,
    )
    assert [(f.id, f.order) for f in flows] == [("ask", 2), ("bm25", 3), ("vector", 3), ("fuse", 4)]


def test_link_ids_default_to_source_dash_target() -> None:
    assert link("app", "llm").id == "app-llm"
    assert link("app", "llm", id="primary").id == "primary"


def test_group_takes_members_inline() -> None:
    assert group("hybrid", "Hybrid retrieval", "bm25", "vectors").members == ["bm25", "vectors"]


def test_evolve_carries_a_component_into_the_next_step_with_changes() -> None:
    llm = entity("llm", "llm", "LLM", 4, 1, status="active")
    moved = evolve(llm, row=2, badges=[badge("strict", "info")])
    assert (moved.row, moved.col, moved.badges[0].text) == (2, 4, "strict")
    assert llm.row == 1


def test_evolve_revalidates_so_bad_values_still_fail() -> None:
    with pytest.raises(ValidationError):
        evolve(entity("llm", "llm", "LLM", 4, 1), label="x" * 25)


def test_helpers_reject_invalid_input_immediately() -> None:
    with pytest.raises(ValidationError):
        flow("lonely", "app")
