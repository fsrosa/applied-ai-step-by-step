"""Per-sample scores and the BFCL AST-checker subset (spec §2.1 item 6). Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from lab.lesson_api import JSON, Scores
from lab.lessons.structured_outputs_tool_calling.dataset import BfclSample
from lab.lessons.structured_outputs_tool_calling.outputs import CallOutput
from lab.lessons.structured_outputs_tool_calling.validation import Call

_STRIP = str.maketrans("", "", " ,./-_*^")


def _norm(text: str) -> str:
    return text.lower().translate(_STRIP)


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _value_ok(value: JSON, expected: JSON, schema: Mapping[str, JSON]) -> bool:
    kind = schema.get("type")
    if isinstance(expected, str):
        return isinstance(value, str) and _norm(value) == _norm(expected)
    if isinstance(expected, bool) or isinstance(value, bool):
        return value is expected
    if _is_number(expected):
        if kind == "integer" and not isinstance(value, int):
            return False
        return _is_number(value) and float(value) == float(expected)  # type: ignore[arg-type]
    if isinstance(expected, list):
        items = schema.get("items")
        item_schema = items if isinstance(items, dict) else {}
        return (
            isinstance(value, list)
            and len(value) == len(expected)
            and all(_value_ok(v, e, item_schema) for v, e in zip(value, expected, strict=True))
        )
    if isinstance(expected, dict):
        props = schema.get("properties")
        return isinstance(value, dict) and _args_ok(
            value, expected, props if isinstance(props, dict) else {}, ()
        )
    return value == expected


def _acceptable(value: JSON, options: Sequence[JSON], schema: Mapping[str, JSON]) -> bool:
    return any(_value_ok(value, o, schema) for o in options if o != "")


def _args_ok(
    args: Mapping[str, JSON],
    expected: Mapping[str, JSON],
    props: Mapping[str, JSON],
    required: Sequence[str],
) -> bool:
    present = {k: v for k, v in args.items() if v is not None}
    if any(k not in expected for k in present):
        return False  # an argument the ground truth does not allow
    if any(k not in present for k in required):
        return False
    for key, options in expected.items():
        opts = options if isinstance(options, list) else [options]
        schema = props.get(key)
        schema = schema if isinstance(schema, dict) else {}
        if key not in present:
            if "" not in opts:
                return False
        elif not _acceptable(present[key], opts, schema):
            return False
    return True


def bfcl_match(call: Call, sample: BfclSample) -> bool:
    """Right function and every argument among the ground truth's acceptable values. Strings
    compare case-insensitively without spaces and `,./-_*^`; an int is accepted for `number`;
    `null` counts as omitted, and omitting is allowed only where the ground truth lists ""."""
    if call.name != sample.expected_name:
        return False
    function = sample.function(call.name)
    if function is None:
        return False
    return _args_ok(call.arguments, sample.expected_args, function.properties, function.required)


def score(sample: BfclSample, output: CallOutput) -> Scores:
    call = output.call
    parsed = call is not None
    valid = parsed and not output.final.violations
    hit = None if output.shortlist is None else sample.expected_name in output.shortlist
    return {
        "parsed": parsed,
        "valid": valid if parsed else None,
        "off_spec": parsed and not valid,
        "correct": call is not None and bfcl_match(call, sample),
        "shortlist_hit": hit,
        "retried": len(output.attempts) > 1,
    }
