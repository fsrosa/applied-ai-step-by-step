"""Provider-facing schemas derived from BFCL function specs (pure)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from lab.lesson_api import JSON, ToolSpec
from lab.lessons.structured_outputs_tool_calling.dataset import Function, mangle

_STRICT_KEYS = ("description", "enum")


def _strict(schema: Mapping[str, JSON], nullable: bool = False) -> dict[str, JSON]:
    """Strict mode: every object lists all its properties as required and forbids extra keys;
    optional properties become nullable instead. Keywords strict mode may refuse are dropped."""
    kind = schema.get("type")
    out: dict[str, JSON] = {k: schema[k] for k in _STRICT_KEYS if k in schema}
    out["type"] = [kind, "null"] if nullable and isinstance(kind, str) else kind
    enum = out.get("enum")
    if nullable and isinstance(enum, list):
        out["enum"] = [*enum, None]
    if kind == "array":
        items = schema.get("items")
        out["items"] = _strict(items) if isinstance(items, dict) else {}
    if kind == "object":
        props = schema.get("properties")
        props = props if isinstance(props, dict) else {}
        req = schema.get("required")
        required = set(req) if isinstance(req, list) else set()
        out["properties"] = {
            name: _strict(p, nullable=name not in required)
            for name, p in props.items()
            if isinstance(p, dict)
        }
        out["required"] = list(props)
        out["additionalProperties"] = False
    return out


def call_schema(function: Function) -> dict[str, JSON]:
    return {
        "type": "object",
        "properties": {
            "name": {"type": "string", "enum": [function.name]},
            "arguments": _strict(function.parameters),
        },
        "required": ["name", "arguments"],
        "additionalProperties": False,
    }


def strict_schema(functions: Sequence[Function]) -> dict[str, JSON]:
    """The `{name, arguments}` call as one strict schema; `anyOf` over candidates when several."""
    calls: list[JSON] = [call_schema(f) for f in functions]
    return calls[0] if len(calls) == 1 else {"anyOf": calls}  # type: ignore[return-value]


def strict_response_format(functions: Sequence[Function]) -> dict[str, JSON]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "function_call",
            "strict": True,
            "schema": strict_schema(functions),
        },
    }


def tool_spec(function: Function) -> ToolSpec:
    params = {"type": "object", **function.parameters}
    return ToolSpec(name=mangle(function.name), description=function.description, parameters=params)


def tool_specs(functions: Sequence[Function]) -> list[ToolSpec]:
    return [tool_spec(f) for f in functions]


def functions_json(functions: Sequence[Function]) -> str:
    """The function specs as pasted into text prompts (original names)."""
    return json.dumps([f.model_dump() for f in functions])
