"""BFCL loader: JSONL, type mapping, mangling, strict-expressible filter."""

from __future__ import annotations

import pytest

from lab.lessons.structured_outputs_tool_calling.dataset import (
    EXCLUDED_REASON_STRICT,
    check_mangling,
    mangle,
    parse_rows,
    strict_expressible,
    to_json_schema,
    unmangle,
)
from tests.lessons.structured_outputs_tool_calling.fixtures import (
    DATASET_DIR,
    load_fixture_rows,
    sample_by_id,
)


def test_loader_reads_jsonl_and_maps_types() -> None:
    samples, dropped, pool = load_fixture_rows()
    assert {s.id for s in samples} >= {"simple_61", "multiple_2", "simple_1"}
    assert dropped["simple_109"] == EXCLUDED_REASON_STRICT
    assert "multiple_9" in dropped
    diabetes = sample_by_id("simple_61")
    assert diabetes.functions[0].parameters["type"] == "object"
    assert diabetes.functions[0].properties["weight"]["type"] == "integer"
    assert diabetes.expected_args["height"] == [70]
    factorial = sample_by_id("simple_1")
    assert factorial.functions[0].name == "math.factorial"
    assert len(pool) >= 10


def test_type_mapping_covers_bfcl_aliases() -> None:
    schema = to_json_schema(
        {
            "type": "dict",
            "properties": {
                "n": {"type": "float"},
                "xs": {"type": "tuple", "items": {"type": "integer"}},
                "extra": {"type": "any"},
            },
            "required": ["n"],
        }
    )
    assert schema["type"] == "object"
    assert schema["properties"]["n"]["type"] == "number"
    assert schema["properties"]["xs"]["type"] == "array"
    assert "type" not in schema["properties"]["extra"]
    assert not strict_expressible(schema)  # `any` has no type


def test_mangling_round_trips_dotted_names() -> None:
    _, _, pool = load_fixture_rows()
    names = [f.name for f in pool if "." in f.name]
    assert names
    for name in names:
        assert unmangle(mangle(name)) == name
    check_mangling(f.name for f in pool)


def test_mangling_collision_raises() -> None:
    with pytest.raises(ValueError, match="mangle"):
        check_mangling(["a.b", "a__dot__b"])


def test_parse_rows_from_fixture_files() -> None:
    parsed = parse_rows(
        "simple",
        (DATASET_DIR / "BFCL_v3_simple.jsonl").read_text(),
        (DATASET_DIR / "possible_answer_simple.jsonl").read_text(),
    )
    assert any(s.id == "simple_61" for s in parsed.samples)
    assert "simple_109" in parsed.dropped
