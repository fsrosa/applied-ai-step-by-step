"""Generated JSON Schema and TypeScript: deterministic, complete, and agreeing with the models."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

from conftest import CONTRACT_DIR, REPO_DIR
from jsonschema import Draft202012Validator

from lesson_contract.schema_gen import build_schemas

TS_TYPES = {
    "lesson.ts": [
        "Lesson",
        "Step",
        "Scene",
        "Entity",
        "Link",
        "Flow",
        "Group",
        "MetricDef",
        "Provenance",
        "EntityKind",
        "Chapter",
        "MetricFormat",
    ],
    "catalog.ts": ["Catalog", "Track", "CatalogEntry", "LessonStatus"],
}


def objects(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            yield node
        for value in node.values():
            yield from objects(value)
    elif isinstance(node, list):
        for value in node:
            yield from objects(value)


def test_generating_twice_produces_identical_schemas() -> None:
    assert build_schemas() == build_schemas()


def test_committed_schemas_match_the_models() -> None:
    for name, text in build_schemas().items():
        assert (CONTRACT_DIR / "schema" / name).read_text(encoding="utf-8") == text, name


def test_schemas_declare_dialect_and_id() -> None:
    for name, text in build_schemas().items():
        schema = json.loads(text)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["$id"].endswith(f"/contract/schema/{name}")
        Draft202012Validator.check_schema(schema)


def test_models_keep_their_titles_but_properties_do_not() -> None:
    lesson = json.loads(build_schemas()["lesson.schema.json"])
    assert lesson["title"] == "Lesson"
    assert {"Step", "Scene", "Entity", "Link", "Flow", "MetricDef", "Provenance"} <= set(
        lesson["$defs"]
    )
    for obj in objects(lesson):
        for prop in obj["properties"].values():
            assert "title" not in prop


def test_every_key_is_required_so_the_site_never_sees_undefined() -> None:
    for text in build_schemas().values():
        for obj in objects(json.loads(text)):
            assert set(obj["required"]) == set(obj["properties"]), obj.get("title")
            assert obj["additionalProperties"] is False


def test_the_example_lesson_validates_against_the_generated_schema(fixture_text: str) -> None:
    schema = json.loads(build_schemas()["lesson.schema.json"])
    errors = list(Draft202012Validator(schema).iter_errors(json.loads(fixture_text)))
    assert errors == []


def test_the_v1_catalog_validates_against_the_generated_schema() -> None:
    schema = json.loads(build_schemas()["catalog.schema.json"])
    catalog = json.loads((REPO_DIR / "lessons" / "catalog.json").read_text(encoding="utf-8"))
    assert list(Draft202012Validator(schema).iter_errors(catalog)) == []


def test_typescript_types_have_no_optional_fields_and_export_the_contract_names() -> None:
    for name, expected in TS_TYPES.items():
        ts = (CONTRACT_DIR / "ts" / name).read_text(encoding="utf-8")
        assert "?:" not in ts
        exported = set(re.findall(r"^export (?:interface|type) (\w+)", ts, flags=re.MULTILINE))
        assert set(expected) <= exported, name
