"""Validators generated from BFCL function specs (pure). The messages are Pydantic's own and go
verbatim into the retry prompt."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, create_model

from lab.lesson_api import JSON
from lab.lessons.structured_outputs_tool_calling.dataset import Function

_STRICT = ConfigDict(extra="forbid", strict=True)
_SCALARS: dict[str, Any] = {"string": str, "integer": int, "number": float, "boolean": bool}
_cache: dict[str, type[BaseModel]] = {}


class Call(BaseModel):
    """A function call as the app would run it (original BFCL name)."""

    model_config = ConfigDict(frozen=True)

    name: str
    arguments: dict[str, JSON]

    def preview(self) -> str:
        return f"{self.name}({json.dumps(self.arguments, ensure_ascii=False)})"


def _type_of(schema: Mapping[str, JSON], model_name: str) -> Any:
    enum = schema.get("enum")
    if isinstance(enum, list) and enum and all(isinstance(v, str | int) for v in enum):
        return Literal[tuple(enum)]
    kind = schema.get("type")
    if kind == "array":
        items = schema.get("items")
        return list[_type_of(items, f"{model_name}_item") if isinstance(items, dict) else Any]  # type: ignore[misc]
    if kind == "object":
        props = schema.get("properties")
        if isinstance(props, dict) and props:
            return _model(model_name, schema)
        return dict[str, Any]
    return _SCALARS.get(kind, Any) if isinstance(kind, str) else Any


def _model(model_name: str, schema: Mapping[str, JSON]) -> type[BaseModel]:
    props = schema.get("properties")
    props = props if isinstance(props, dict) else {}
    req = schema.get("required")
    required = set(req) if isinstance(req, list) else set()
    fields: dict[str, Any] = {}
    for i, (name, prop) in enumerate(props.items()):
        if not isinstance(prop, dict):
            continue
        annotation = _type_of(prop, f"{model_name}_{i}")
        if name in required:
            fields[f"f{i}"] = (annotation, Field(alias=name))
        else:
            fields[f"f{i}"] = (annotation | None, Field(default=None, alias=name))
    return create_model(model_name, __config__=_STRICT, **fields)


def build_validator(function: Function) -> type[BaseModel]:
    """A Pydantic model of the function's arguments: required params, BFCL types (no numeric
    strings, ints for `integer`, an int is accepted for `number`), enums, no unknown keys."""
    key = json.dumps(function.model_dump(), sort_keys=True)
    if key not in _cache:
        _cache[key] = _model("arguments", function.parameters)
    return _cache[key]


def _messages(exc: ValidationError) -> list[str]:
    out = []
    for err in exc.errors(include_url=False):
        loc = ".".join(str(p) for p in err["loc"])
        out.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return out


def validate(call: Call, candidates: Sequence[Function]) -> list[str]:
    """Human-readable violations; empty when the call is one the app can run."""
    function = next((f for f in candidates if f.name == call.name), None)
    if function is None:
        names = ", ".join(f.name for f in candidates)
        return [f"name: '{call.name}' is not one of the available functions ({names})"]
    try:
        build_validator(function).model_validate(call.arguments)
    except ValidationError as exc:
        return _messages(exc)
    return []
