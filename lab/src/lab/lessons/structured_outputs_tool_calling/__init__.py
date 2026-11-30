"""Lesson `structured-outputs-tool-calling`: BFCL structured outputs and tool calling."""

from __future__ import annotations

import json

from lab.domain.types import ChatRequest
from lab.lesson_api import FakeReply, LessonModule, ToolCall
from lab.lessons.structured_outputs_tool_calling.dataset import SOURCE, mangle
from lab.lessons.structured_outputs_tool_calling.metrics import METRICS
from lab.lessons.structured_outputs_tool_calling.narrative import CLAIMS, LESSON_ID, build_lesson
from lab.lessons.structured_outputs_tool_calling.prepare import prepare, prepare_estimate
from lab.lessons.structured_outputs_tool_calling.scoring import score
from lab.lessons.structured_outputs_tool_calling.tools import STUB_RESULT
from lab.lessons.structured_outputs_tool_calling.variants import VARIANTS


def _anchor_call(question: str) -> tuple[str, dict] | None:
    q = question.lower()
    if "diabetes" in q or "lightly active" in q:
        return "diabetes_prediction", {
            "weight": 150,
            "height": 70,
            "activity_level": "lightly active",
        }
    if "capital of brazil" in q:
        return "country_info.capital", {"country": "Brazil"}
    if "factorial" in q:
        return "math.factorial", {"number": 5}
    if "base of 10" in q and "height of 5" in q:
        return "calculate_triangle_area", {"base": 10, "height": 5, "unit": "units"}
    if "sides: 3, 4, and 5" in q:
        return "math.triangle_area_heron", {"side1": 3, "side2": 4, "side3": 5}
    return None


def _call_for_tools(question: str, tool_names: list[str]) -> tuple[str, dict]:
    anchor = _anchor_call(question)
    if anchor is not None:
        name, args = anchor
        mangled = mangle(name)
        if mangled in tool_names or name in tool_names:
            return (mangled if mangled in tool_names else name), args
    name = tool_names[0]
    return name, {}


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline previews: prompt-only fences, JSON-mode enum drift, validate retry, tool loop."""
    if req.role != "generator":
        return "OK"
    user = next((m.content or "" for m in reversed(req.messages) if m.role == "user"), "")
    # Retry turns append a user message that starts with the fix instruction.
    fixing = user.startswith("Fix these errors")
    question = next(
        (
            m.content or ""
            for m in req.messages
            if m.role == "user" and not (m.content or "").startswith("Fix these errors")
        ),
        user,
    )
    has_tool_result = any(m.role == "tool" for m in req.messages)

    if req.tools:
        if has_tool_result:
            return "Based on the tool result, here is the answer."
        names = [t.name for t in req.tools]
        tool_name, args = _call_for_tools(question, names)
        if not fixing and "diabetes" in question.lower() and (sum(map(ord, question)) % 3 == 0):
            args = {**args, "activity_level": "lightly-active"}
        return FakeReply(
            tool_calls=(ToolCall(id="call_1", name=tool_name, arguments=json.dumps(args)),)
        )

    anchor = _anchor_call(question) or ("unknown", {})
    name, args = anchor
    fmt = req.response_format
    is_json = isinstance(fmt, dict) and fmt.get("type") in {"json_object", "json_schema"}

    if not is_json:
        payload = {"name": name, "arguments": args}
        if sum(map(ord, question)) % 3 == 0:
            return f"Sure, here you go:\n```json\n{json.dumps(payload)}\n```"
        return json.dumps(payload)

    if (
        not fixing
        and isinstance(fmt, dict)
        and fmt.get("type") == "json_object"
        and "diabetes" in question.lower()
        and sum(map(ord, question)) % 2 == 0
    ):
        args = {**args, "activity_level": "lightly-active"}
    return json.dumps({"name": name, "arguments": args})


LESSON: LessonModule = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator", "embedder"}),
    dataset=SOURCE,
    default_sample=100,
    sample_seed=20261130,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    prepare_version="1",
    prepare_estimate=prepare_estimate,
    fake_responder=fake_responder,
    notes=(
        "BFCL simple/multiple tool results are stubs.",
        f"Stub executor returns: {STUB_RESULT}",
    ),
)
