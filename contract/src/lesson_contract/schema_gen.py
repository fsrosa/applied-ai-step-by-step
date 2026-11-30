"""JSON Schema generation (spec §4). Pure: models in, serialized schema text out."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import GenerateJsonSchema

from lesson_contract.models import Catalog, Lesson

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_BASE_URL = "https://github.com/fsrosa/applied-ai-step-by-step/contract/schema/"

SCHEMA_MODELS: dict[str, type[BaseModel]] = {
    "lesson.schema.json": Lesson,
    "catalog.schema.json": Catalog,
}


class _ContractSchemaGenerator(GenerateJsonSchema):
    """Keeps model titles (named TS types) but drops per-property titles (json2ts aliases).

    Also drops `default`: every key is required in the serialization schema, and json2ts
    inlines a `$ref` that has a sibling `default` instead of keeping the named type.
    """

    def field_title_should_be_set(self, schema: Any) -> bool:
        return False

    def default_schema(self, schema: Any) -> Any:
        return self.generate_inner(schema["schema"])


def build_schema(model: type[BaseModel], filename: str) -> dict[str, Any]:
    body = model.model_json_schema(mode="serialization", schema_generator=_ContractSchemaGenerator)
    return {"$schema": SCHEMA_DIALECT, "$id": SCHEMA_BASE_URL + filename, **body}


def build_schemas() -> dict[str, str]:
    return {
        filename: json.dumps(build_schema(model, filename), indent=2, sort_keys=True) + "\n"
        for filename, model in SCHEMA_MODELS.items()
    }
