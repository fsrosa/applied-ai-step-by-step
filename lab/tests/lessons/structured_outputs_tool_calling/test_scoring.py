"""BFCL AST subset scoring and parse/off_spec semantics."""

from __future__ import annotations

from lab.domain import aggregate as agg
from lab.domain.types import SampleRecord
from lab.lessons.structured_outputs_tool_calling.outputs import Attempt, CallOutput
from lab.lessons.structured_outputs_tool_calling.parsing import parse_text_call
from lab.lessons.structured_outputs_tool_calling.scoring import bfcl_match, score
from lab.lessons.structured_outputs_tool_calling.validation import Call
from tests.lessons.structured_outputs_tool_calling.fixtures import sample_by_id


def test_fenced_json_is_a_parse_failure() -> None:
    sample = sample_by_id("simple_61")
    raw = '```json\n{"name": "diabetes_prediction", "arguments": {"weight": 150}}\n```'
    call, error = parse_text_call(raw)
    assert call is None and error
    out = CallOutput(attempts=[Attempt(raw=raw, parse_error=error)], call=None)
    scores = score(sample, out)
    assert scores["parsed"] is False
    assert scores["off_spec"] is False


def test_bfcl_match_simple_61() -> None:
    sample = sample_by_id("simple_61")
    good = Call(
        name="diabetes_prediction",
        arguments={"weight": 150, "height": 70, "activity_level": "lightly active"},
    )
    assert bfcl_match(good, sample)
    bad_height = Call(
        name="diabetes_prediction",
        arguments={"weight": 150, "height": 5.10, "activity_level": "lightly active"},
    )
    assert not bfcl_match(bad_height, sample)


def test_bfcl_match_multiple_and_string_coercion() -> None:
    sample = sample_by_id("multiple_2")
    wrong = Call(name="country_info.largest_city", arguments={"country": "Brazil"})
    assert not bfcl_match(wrong, sample)
    good = Call(name="country_info.capital", arguments={"country": "Brazil "})
    assert bfcl_match(good, sample)
    case = Call(name="country_info.capital", arguments={"country": "brazil"})
    assert bfcl_match(case, sample)


def test_schema_violation_rate_skips_unparsed() -> None:
    records = [
        SampleRecord(
            sample_id="a",
            status="ok",
            scores={"parsed": False, "off_spec": False, "correct": False},
        ),
        SampleRecord(
            sample_id="b",
            status="ok",
            scores={"parsed": True, "off_spec": True, "correct": False},
        ),
        SampleRecord(
            sample_id="c",
            status="ok",
            scores={"parsed": True, "off_spec": False, "correct": True},
        ),
    ]
    rate = agg.rate("off_spec")(records, None)  # type: ignore[arg-type]
    assert rate == 1 / 3


def test_tool_success_ignores_final_text_answer() -> None:
    sample = sample_by_id("multiple_2")
    call = Call(name="country_info.capital", arguments={"country": "Brazil"})
    out = CallOutput(
        attempts=[Attempt(raw=call.preview(), violations=[])],
        call=call,
        answer="The capital is Brasília.",
    )
    assert score(sample, out)["correct"] is True
