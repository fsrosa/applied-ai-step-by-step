"""Validator factory messages on real BFCL specs."""

from __future__ import annotations

from lab.lessons.structured_outputs_tool_calling.validation import Call, validate
from tests.lessons.structured_outputs_tool_calling.fixtures import sample_by_id


def test_enum_violation_on_simple_61() -> None:
    sample = sample_by_id("simple_61")
    call = Call(
        name="diabetes_prediction",
        arguments={"weight": 150, "height": 70, "activity_level": "lightly-active"},
    )
    errors = validate(call, sample.functions)
    assert errors
    assert any("activity_level" in e for e in errors)


def test_integer_rejects_numeric_string() -> None:
    sample = sample_by_id("simple_61")
    call = Call(
        name="diabetes_prediction",
        arguments={"weight": 150, "height": "70", "activity_level": "lightly active"},
    )
    errors = validate(call, sample.functions)
    assert errors
    assert any("height" in e for e in errors)


def test_float_accepts_int() -> None:
    sample = sample_by_id("multiple_1")
    circle = next(f for f in sample.functions if f.name == "math.circle_area")
    call = Call(name="math.circle_area", arguments={"radius": 3})
    assert validate(call, [circle]) == []


def test_missing_required_and_unknown_key() -> None:
    sample = sample_by_id("simple_61")
    missing = Call(name="diabetes_prediction", arguments={"weight": 150})
    assert any(
        "height" in e or "required" in e.lower() or "Field required" in e
        for e in validate(missing, sample.functions)
    )
    unknown = Call(
        name="diabetes_prediction",
        arguments={
            "weight": 150,
            "height": 70,
            "activity_level": "lightly active",
            "extra": True,
        },
    )
    assert validate(unknown, sample.functions)


def test_unknown_function_name() -> None:
    sample = sample_by_id("simple_61")
    call = Call(name="not_a_function", arguments={})
    errors = validate(call, sample.functions)
    assert errors and "not_a_function" in errors[0]
