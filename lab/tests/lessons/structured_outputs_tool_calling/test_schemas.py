"""Strict schema builder for simple and multiple BFCL rows."""

from __future__ import annotations

from lab.lessons.structured_outputs_tool_calling.schemas import strict_schema, tool_specs
from tests.lessons.structured_outputs_tool_calling.fixtures import sample_by_id


def test_strict_schema_simple_requires_all_props() -> None:
    sample = sample_by_id("simple_61")
    schema = strict_schema(sample.functions)
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    args = schema["properties"]["arguments"]
    assert set(args["required"]) == set(args["properties"])
    assert args["additionalProperties"] is False
    assert "lightly active" in args["properties"]["activity_level"]["enum"]


def test_strict_schema_multiple_uses_any_of() -> None:
    sample = sample_by_id("multiple_1")
    schema = strict_schema(sample.functions)
    assert "anyOf" in schema
    names = {branch["properties"]["name"]["enum"][0] for branch in schema["anyOf"]}
    assert names == {f.name for f in sample.functions}
    for branch in schema["anyOf"]:
        assert branch["additionalProperties"] is False
        args = branch["properties"]["arguments"]
        assert set(args["required"]) == set(args["properties"])


def test_tool_specs_mangle_dotted_names() -> None:
    sample = sample_by_id("multiple_2")
    specs = tool_specs(sample.functions)
    assert {s.name for s in specs} == {
        "country_info__dot__largest_city",
        "country_info__dot__capital",
        "country_info__dot__population",
    }
