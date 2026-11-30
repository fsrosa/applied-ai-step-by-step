"""Lesson rules L1-L22: what a lab author can and cannot ship in one lesson."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest
from conftest import TODAY, Data, Violations, collect_violations
from pydantic import ValidationError

from lesson_contract import ContractViolation, Lesson
from lesson_contract import issues as codes


def codes_of(found: list[Any]) -> list[str]:
    return [issue.code for issue in found]


def entity(id_: str, kind: str, col: int, row: int) -> Data:
    return {
        "id": id_,
        "kind": kind,
        "label": id_.title(),
        "sublabel": None,
        "col": col,
        "row": row,
        "status": "idle",
        "badges": [],
    }


def link(id_: str, source: str, target: str) -> Data:
    return {
        "id": id_,
        "source": source,
        "target": target,
        "label": None,
        "style": "solid",
        "arrow": "end",
    }


def flow(id_: str, *path: str, order: int = 0) -> Data:
    return {
        "id": id_,
        "path": list(path),
        "kind": "request",
        "label": None,
        "payload": None,
        "order": order,
        "duration_ms": None,
    }


# --- Happy path ---------------------------------------------------------------------------


def test_a_well_formed_lesson_is_accepted(lesson_data: Data, violations: Violations) -> None:
    assert violations(lesson_data) == []


def test_every_problem_in_a_lesson_is_reported_at_once(lesson_data: Data) -> None:
    lesson_data["steps"][1]["scene"]["flows"].append(flow("ghost", "app", "nowhere"))
    lesson_data["steps"][2]["metrics"].pop("success_rate")
    lesson_data["provenance"]["run_date"] = "2027-01-01"

    with pytest.raises(ValidationError) as err:
        Lesson.model_validate(lesson_data, context={"today": TODAY})

    message = str(err.value)
    assert "flow_unknown_entity at steps[1].scene.flows[2].path[1]" in message
    assert "metric_values_mismatch at steps[2].metrics" in message
    assert "run_date_in_future at provenance.run_date" in message
    cause = err.value.errors()[0]["ctx"]["error"]
    assert isinstance(cause, ContractViolation)
    assert len(cause.issues) == 3


# --- L1, L2, L3 ---------------------------------------------------------------------------


def test_two_steps_cannot_share_an_id(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["id"] = "prompt-only"
    found = violations(lesson_data)
    assert codes.DUPLICATE_STEP_ID in codes_of(found)
    assert found[0].path == "steps[1].id"


def test_two_metrics_cannot_share_an_id(lesson_data: Data, violations: Violations) -> None:
    lesson_data["metrics"][1]["id"] = "success_rate"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found if i.code == codes.DUPLICATE_METRIC_ID] == [
        (codes.DUPLICATE_METRIC_ID, "metrics[1].id")
    ]


def test_a_goal_must_point_at_an_existing_step(lesson_data: Data, violations: Violations) -> None:
    lesson_data["goals"][0]["step"] = "deleted-step"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.GOAL_UNKNOWN_STEP, "goals[0].step")]


# --- L4, L17, L22: metrics ----------------------------------------------------------------


def test_a_step_missing_a_declared_metric_is_rejected(
    lesson_data: Data, violations: Violations
) -> None:
    del lesson_data["steps"][0]["metrics"]["tokens_per_request"]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.METRIC_VALUES_MISMATCH, "steps[0].metrics")]
    assert "tokens_per_request" in found[0].message


def test_a_step_reporting_an_undeclared_metric_is_rejected(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][2]["metrics"]["recall_at_k"] = 0.9
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.METRIC_VALUES_MISMATCH, "steps[2].metrics")]
    assert "recall_at_k" in found[0].message


def test_a_metric_not_measured_yet_can_be_null(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["metrics"]["success_rate"] = None
    assert violations(lesson_data) == []


def test_step_metrics_are_stored_in_declared_order_whatever_order_the_lab_used(
    lesson_data: Data,
) -> None:
    lesson_data["steps"][1]["metrics"] = dict(reversed(lesson_data["steps"][1]["metrics"].items()))
    lesson = Lesson.model_validate(lesson_data, context={"today": TODAY})
    assert list(lesson.steps[1].metrics) == [m.id for m in lesson.metrics]


def test_negative_metric_values_are_rejected(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["metrics"]["latency_p50_ms"] = -1.0
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.METRIC_VALUE_INVALID, "steps[1].metrics.latency_p50_ms")
    ]


def test_zero_is_a_valid_metric_value(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["metrics"]["latency_p50_ms"] = 0.0
    assert violations(lesson_data) == []


def test_a_percentage_is_a_fraction_up_to_exactly_one(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][1]["metrics"]["success_rate"] = 1.0
    assert violations(lesson_data) == []

    lesson_data["steps"][1]["metrics"]["success_rate"] = 1.0001
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.METRIC_VALUE_INVALID, "steps[1].metrics.success_rate")
    ]


def test_non_percentage_metrics_can_exceed_one(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["metrics"]["tokens_per_request"] = 4900.0
    assert violations(lesson_data) == []


@pytest.mark.parametrize("fmt", ["percent", "duration_ms", "usd"])
def test_self_describing_formats_cannot_carry_a_unit(
    lesson_data: Data, violations: Violations, fmt: str
) -> None:
    lesson_data["metrics"][1]["format"] = fmt
    lesson_data["metrics"][1]["unit"] = "ms"
    lesson_data["steps"][0]["metrics"]["latency_p50_ms"] = 0.5
    lesson_data["steps"][1]["metrics"]["latency_p50_ms"] = 0.5
    lesson_data["steps"][2]["metrics"]["latency_p50_ms"] = 0.5
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.METRIC_UNIT_INVALID, "metrics[1].unit")]


@pytest.mark.parametrize("fmt", ["integer", "decimal"])
def test_counts_can_carry_a_unit(lesson_data: Data, violations: Violations, fmt: str) -> None:
    lesson_data["metrics"][2]["format"] = fmt
    assert violations(lesson_data) == []


def test_measured_numbers_need_a_variant_and_sample_size(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][1]["measurement"] = None
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.MEASUREMENT_MISSING, "steps[1].measurement")
    ]


def test_a_step_with_no_numbers_yet_needs_no_measurement(
    lesson_data: Data, violations: Violations
) -> None:
    step = lesson_data["steps"][0]
    step["measurement"] = None
    step["metrics"] = dict.fromkeys(step["metrics"])
    assert violations(lesson_data) == []


# --- L5: chapter order --------------------------------------------------------------------


def chapters(lesson_data: Data, *names: str) -> None:
    template = lesson_data["steps"][1]
    lesson_data["steps"] = [
        {**template, "id": f"s{i}", "chapter": name} for i, name in enumerate(names)
    ]
    lesson_data["goals"][0]["step"] = "s0"


def test_a_lesson_must_open_with_a_problem(lesson_data: Data, violations: Violations) -> None:
    chapters(lesson_data, "technique", "technique", "recap")
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.CHAPTER_ORDER, "steps[0].chapter")]


def test_a_lesson_must_close_with_a_recap(lesson_data: Data, violations: Violations) -> None:
    chapters(lesson_data, "problem", "technique", "tradeoff")
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.CHAPTER_ORDER, "steps[2].chapter")]


def test_recaps_cannot_appear_before_the_end(lesson_data: Data, violations: Violations) -> None:
    chapters(lesson_data, "problem", "recap", "technique", "recap")
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.CHAPTER_ORDER, "steps[1].chapter")]


def test_a_lesson_needs_at_least_one_technique(lesson_data: Data, violations: Violations) -> None:
    chapters(lesson_data, "problem", "tradeoff", "recap")
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.CHAPTER_ORDER, "steps")]


def test_tradeoffs_fit_anywhere_between_and_recaps_can_be_several(
    lesson_data: Data, violations: Violations
) -> None:
    chapters(lesson_data, "problem", "tradeoff", "technique", "tradeoff", "recap", "recap")
    assert violations(lesson_data) == []


# --- L6-L11: scene integrity --------------------------------------------------------------


@pytest.mark.parametrize("collection", ["entities", "links", "flows"])
def test_scene_ids_are_unique_per_collection(
    lesson_data: Data, violations: Violations, collection: str
) -> None:
    scene = lesson_data["steps"][1]["scene"]
    scene[collection].append(dict(scene[collection][0]))
    assert codes.DUPLICATE_SCENE_ID in codes_of(violations(lesson_data))


def test_group_ids_are_unique_in_a_scene(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["scene"]["groups"] = [
        {"id": "g", "label": "Path", "members": ["app"]},
        {"id": "g", "label": "Model", "members": ["llm"]},
    ]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.DUPLICATE_SCENE_ID, "steps[1].scene.groups[1].id")
    ]


def test_the_same_id_may_be_an_entity_and_a_link(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["scene"]["links"][0]["id"] = "app"
    assert violations(lesson_data) == []


def test_a_link_to_a_missing_component_is_rejected(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["scene"]["links"].append(link("app-db", "app", "database"))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.LINK_UNKNOWN_ENTITY, "steps[0].scene.links[2].target")
    ]


def test_a_component_cannot_link_to_itself(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["links"].append(link("loop", "app", "app"))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.LINK_SELF_LOOP, "steps[0].scene.links[2]")]


def test_two_links_cannot_join_the_same_pair_even_reversed(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["scene"]["links"].append(link("llm-app", "llm", "app"))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.DUPLICATE_LINK_PAIR, "steps[0].scene.links[2]")
    ]


def test_a_flow_cannot_visit_a_missing_component(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["flows"].append(flow("lost", "app", "tool"))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.FLOW_UNKNOWN_ENTITY, "steps[0].scene.flows[2].path[1]")
    ]


def test_a_flow_cannot_travel_between_unlinked_components(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["scene"]["flows"].append(flow("jump", "user", "app", "llm", "user"))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.FLOW_NO_LINK, "steps[0].scene.flows[2].path[3]")
    ]


def test_a_flow_may_travel_against_the_link_direction(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["scene"]["flows"].append(flow("answer", "llm", "app", "user", order=2))
    assert violations(lesson_data) == []


def test_components_must_sit_inside_the_grid(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["entities"].append(entity("cache", "cache", 3, 1))
    assert violations(lesson_data) == []

    lesson_data["steps"][0]["scene"]["entities"][-1]["col"] = 4
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.ENTITY_OUT_OF_BOUNDS, "steps[0].scene.entities[3]")
    ]


def test_components_cannot_sit_below_the_last_row(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["scene"]["entities"].append(entity("cache", "cache", 0, 2))
    found = violations(lesson_data)
    assert codes_of(found) == [codes.ENTITY_OUT_OF_BOUNDS]


def test_two_components_cannot_share_a_cell(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["entities"].append(entity("cache", "cache", 2, 0))
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.ENTITY_CELL_COLLISION, "steps[0].scene.entities[3]")
    ]
    assert "'llm'" in found[0].message


def test_a_group_lists_only_components_in_the_scene(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][1]["scene"]["groups"] = [
        {"id": "checks", "label": "Checks", "members": ["validator", "guardrail"]}
    ]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.GROUP_UNKNOWN_MEMBER, "steps[1].scene.groups[0].members[1]")
    ]


def test_a_component_belongs_to_at_most_one_group(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][1]["scene"]["groups"] = [
        {"id": "serving", "label": "Serving", "members": ["app", "llm"]},
        {"id": "checks", "label": "Checks", "members": ["validator", "app"]},
    ]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.GROUP_OVERLAP, "steps[1].scene.groups[1].members[1]")
    ]


# --- L14, L15, L16 ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("where", "expected_path"),
    [
        (lambda d: d["steps"][1]["body"], "steps[1].body[1]"),
        (lambda d: d["steps"][1]["in_production"], "steps[1].in_production[1]"),
        (lambda d: d["goals"], "goals[1].text"),
    ],
)
def test_raw_html_is_rejected_in_markdown_text(
    lesson_data: Data, violations: Violations, where: Any, expected_path: str
) -> None:
    target = where(lesson_data)
    if expected_path.startswith("goals"):
        target.append({"text": "Read <b>this</b>", "step": "recap"})
    else:
        target.append("Read <b>this</b> first.")
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.RAW_HTML, expected_path)]


@pytest.mark.parametrize("text", ["</div> leftover", "<!-- note -->", "<script>x</script>"])
def test_closing_tags_comments_and_scripts_count_as_html(
    lesson_data: Data, violations: Violations, text: str
) -> None:
    lesson_data["steps"][0]["callout"] = {"kind": "warning", "text": text}
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.RAW_HTML, "steps[0].callout.text")]


@pytest.mark.parametrize("text", ["Keep p95 < 2 s.", "Retries <5% of requests.", "a <= b"])
def test_comparisons_in_prose_are_not_html(
    lesson_data: Data, violations: Violations, text: str
) -> None:
    lesson_data["steps"][0]["body"] = [text]
    assert violations(lesson_data) == []


def test_a_lesson_needs_at_least_one_in_production_note(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][1]["in_production"] = []
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.MISSING_IN_PRODUCTION, "steps")]


def test_a_component_keeps_its_kind_across_steps(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][2]["scene"]["entities"][2]["kind"] = "agent"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.ENTITY_KIND_CHANGED, "steps[2].scene.entities[2].kind")
    ]
    assert "'llm' in step 'prompt-only'" in found[0].message


def test_a_component_may_move_and_be_relabelled_across_steps(
    lesson_data: Data, violations: Violations
) -> None:
    llm = lesson_data["steps"][2]["scene"]["entities"][2]
    llm.update(col=3, row=1, label="LLM (strict)", status="warning")
    assert violations(lesson_data) == []


# --- L19, L20, L21 ------------------------------------------------------------------------


def test_a_run_dated_today_is_accepted(lesson_data: Data) -> None:
    lesson_data["provenance"]["run_date"] = TODAY.isoformat()
    assert collect_violations(lesson_data, today=TODAY) == []


def test_a_run_dated_in_the_future_is_rejected(lesson_data: Data) -> None:
    lesson_data["provenance"]["run_date"] = (TODAY + dt.timedelta(days=1)).isoformat()
    found = collect_violations(lesson_data, today=TODAY)
    assert [(i.code, i.path) for i in found] == [(codes.RUN_DATE_IN_FUTURE, "provenance.run_date")]


def test_trace_links_must_be_https(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][1]["trace_url"] = "https://langfuse.example.com/trace/1"
    assert violations(lesson_data) == []

    lesson_data["steps"][1]["trace_url"] = "http://langfuse.example.com/trace/1"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.TRACE_URL_SCHEME, "steps[1].trace_url")]


def test_dataset_links_must_be_https(lesson_data: Data, violations: Violations) -> None:
    lesson_data["provenance"]["datasets"][0]["url"] = "ftp://example.org/bfcl"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.TRACE_URL_SCHEME, "provenance.datasets[0].url")
    ]


def test_code_snippets_stop_at_forty_lines(lesson_data: Data, violations: Violations) -> None:
    forty_lines = "\n".join(["x = 1"] * 40)
    lesson_data["steps"][1]["code"] = {"language": "python", "source": forty_lines, "caption": None}
    assert violations(lesson_data) == []

    lesson_data["steps"][1]["code"]["source"] = forty_lines + "\ny = 2"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.CODE_TOO_LONG, "steps[1].code.source")]


# --- Shape (Pydantic field constraints) ---------------------------------------------------


def test_unknown_keys_are_rejected(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["entities"][0]["colour"] = "teal"
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.INVALID_SHAPE, "steps[0].scene.entities[0].colour")
    ]


@pytest.mark.parametrize("bad_id", ["Upper", "trailing-", "two--dashes", "x" * 65, "sp ace"])
def test_ids_are_lowercase_slugs(lesson_data: Data, violations: Violations, bad_id: str) -> None:
    lesson_data["id"] = bad_id
    assert codes_of(violations(lesson_data)) == [codes.INVALID_SHAPE]


def test_a_lesson_has_between_three_and_twelve_steps(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"] = lesson_data["steps"][:2]
    assert codes_of(violations(lesson_data)) == [codes.INVALID_SHAPE]


def test_an_entity_carries_at_most_three_badges(lesson_data: Data, violations: Violations) -> None:
    lesson_data["steps"][0]["scene"]["entities"][0]["badges"] = [{"text": "b", "tone": "info"}] * 4
    assert codes_of(violations(lesson_data)) == [codes.INVALID_SHAPE]


def test_schema_version_is_the_integer_one(lesson_data: Data, violations: Violations) -> None:
    lesson_data["schema_version"] = 2
    assert codes_of(violations(lesson_data)) == [codes.INVALID_SHAPE]


# --- Seed fixture (Scenario 1 and 2) ------------------------------------------------------


def test_the_example_lesson_builds_and_round_trips_byte_identically(fixture_text: str) -> None:
    lesson = Lesson.model_validate_json(fixture_text, context={"today": TODAY})
    assert lesson.model_dump_json(indent=2) + "\n" == fixture_text
    assert len(lesson.steps) == 8
    assert len(lesson.metrics) == 6


def test_breaking_a_flow_in_the_example_names_step_flow_and_hop(fixture_text: str) -> None:
    data = json.loads(fixture_text)
    data["steps"][4]["scene"]["flows"][2]["path"] = ["llm", "tool"]
    found = collect_violations(data)
    assert [(i.code, i.path) for i in found] == [
        (codes.FLOW_NO_LINK, "steps[4].scene.flows[2].path[1]")
    ]
    assert "'llm' to 'tool'" in found[0].message
