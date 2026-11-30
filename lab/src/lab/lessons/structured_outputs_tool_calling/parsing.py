"""Turning model output into a `Call` (pure). No cleanup: a fenced answer is a parse failure."""

from __future__ import annotations

import json
from collections.abc import Sequence

from lab.lesson_api import ToolCall
from lab.lessons.structured_outputs_tool_calling.dataset import unmangle
from lab.lessons.structured_outputs_tool_calling.validation import Call

type Parse = tuple[Call | None, str | None]


def _call(data: object) -> Parse:
    if not isinstance(data, dict):
        return None, "not a JSON object"
    name, arguments = data.get("name"), data.get("arguments")
    if not isinstance(name, str):
        return None, "missing 'name'"
    if not isinstance(arguments, dict):
        return None, "missing 'arguments' object"
    return Call(name=name, arguments=arguments), None


def parse_text_call(raw: str | None) -> Parse:
    """`json.loads` on the content as is, then the `{name, arguments}` shape."""
    if not raw or not raw.strip():
        return None, "empty response"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, f"JSONDecodeError: {exc.msg}"
    return _call(data)


def parse_tool_call(tool_calls: Sequence[ToolCall]) -> Parse:
    """The first tool call, with its mangled name restored."""
    if not tool_calls:
        return None, "no tool call"
    first = tool_calls[0]
    try:
        arguments = json.loads(first.arguments or "{}")
    except json.JSONDecodeError as exc:
        return None, f"JSONDecodeError in tool arguments: {exc.msg}"
    return _call({"name": unmangle(first.name), "arguments": arguments})
