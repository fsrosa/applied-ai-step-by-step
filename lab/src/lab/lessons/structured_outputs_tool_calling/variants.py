"""Seven measured variants: prompt-only JSON through tools and shortlist."""

from __future__ import annotations

import json
from collections.abc import Sequence

from lab.lesson_api import CallEstimate, FnVariant, Message, RunContext, ToolCall
from lab.lessons.structured_outputs_tool_calling.dataset import BfclSample
from lab.lessons.structured_outputs_tool_calling.outputs import Attempt, CallOutput
from lab.lessons.structured_outputs_tool_calling.parsing import parse_text_call, parse_tool_call
from lab.lessons.structured_outputs_tool_calling.prepare import LessonResources
from lab.lessons.structured_outputs_tool_calling.schemas import (
    functions_json,
    strict_response_format,
    tool_specs,
)
from lab.lessons.structured_outputs_tool_calling.tools import STUB_RESULT, shortlist, tool_set
from lab.lessons.structured_outputs_tool_calling.validation import Call, validate
from lab.ports import GatewayHttpError

MAX_TOKENS = 512
TOOL_EXTRA = {"parallel_tool_calls": False}

SYSTEM = (
    "You can call these functions:\n"
    "{functions}\n"
    'Reply ONLY with a JSON object {{"name": ..., "arguments": {{...}}}}'
)

# Spec §6 token estimates (chars/4 on pinned data).
ESTIMATES = {
    "prompt_only": CallEstimate(390, 60),
    "json_mode": CallEstimate(390, 60),
    "validate_retry": (CallEstimate(390, 60), CallEstimate(170, 20)),  # ~30% retry worst case
    "strict_validated": (CallEstimate(640, 60), CallEstimate(170, 20)),
    "native_tools_5": (CallEstimate(1_050, 50), CallEstimate(500, 50)),
    "native_tools_48": (CallEstimate(12_150, 50), CallEstimate(500, 50)),
    "tool_shortlist_6": (
        CallEstimate(21, 0, role="embedder"),
        CallEstimate(1_310, 50),
        CallEstimate(500, 50),
    ),
}


def _system(sample: BfclSample) -> str:
    return SYSTEM.format(functions=functions_json(sample.functions))


def _attempt(raw: str, call: Call | None, error: str | None, candidates: Sequence) -> Attempt:
    violations = validate(call, candidates) if call is not None else []
    return Attempt(raw=raw, parse_error=error, violations=violations)


def _retry_message(attempt: Attempt) -> str:
    errors = attempt.violations or ([attempt.parse_error] if attempt.parse_error else ["invalid"])
    return "Fix these errors and reply again:\n" + "\n".join(errors)


async def _text_variant(
    sample: BfclSample,
    ctx: RunContext,
    *,
    response_format: dict | None = None,
    retry: bool = False,
    strict: bool = False,
) -> CallOutput:
    messages: list[Message] = [
        Message(role="system", content=_system(sample)),
        Message(role="user", content=sample.question),
    ]
    attempts: list[Attempt] = []
    call: Call | None = None
    accepted: bool | None = None
    rounds = 2 if retry else 1
    for i in range(rounds):
        fmt = response_format
        if strict and i == 0:
            fmt = strict_response_format(sample.functions)
            try:
                result = await ctx.chat(
                    "generator", messages, response_format=fmt, max_tokens=MAX_TOKENS
                )
                accepted = True
            except GatewayHttpError:
                accepted = False
                result = await ctx.chat(
                    "generator",
                    messages,
                    response_format={"type": "json_object"},
                    max_tokens=MAX_TOKENS,
                )
        else:
            result = await ctx.chat(
                "generator", messages, response_format=fmt, max_tokens=MAX_TOKENS
            )
        raw = result.content or ""
        call, error = parse_text_call(raw)
        attempt = _attempt(raw, call, error, sample.functions)
        attempts.append(attempt)
        if call is not None and not attempt.violations:
            break
        if i + 1 >= rounds:
            break
        messages.append(Message(role="assistant", content=raw))
        messages.append(Message(role="user", content=_retry_message(attempt)))
    return CallOutput(
        attempts=attempts,
        call=call,
        question=sample.question,
        json_schema_accepted=accepted,
    )


async def prompt_only(sample: BfclSample, ctx: RunContext, _: LessonResources) -> CallOutput:
    return await _text_variant(sample, ctx)


async def json_mode(sample: BfclSample, ctx: RunContext, _: LessonResources) -> CallOutput:
    return await _text_variant(sample, ctx, response_format={"type": "json_object"})


async def validate_retry(sample: BfclSample, ctx: RunContext, _: LessonResources) -> CallOutput:
    return await _text_variant(sample, ctx, response_format={"type": "json_object"}, retry=True)


async def strict_validated(sample: BfclSample, ctx: RunContext, _: LessonResources) -> CallOutput:
    return await _text_variant(sample, ctx, retry=True, strict=True)


async def _tool_loop(
    sample: BfclSample,
    ctx: RunContext,
    tools: list,
    *,
    shortlist_names: list[str] | None = None,
) -> CallOutput:
    specs = tool_specs(tools)
    messages: list[Message] = [Message(role="user", content=sample.question)]
    attempts: list[Attempt] = []
    call: Call | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    for i in range(2):
        result = await ctx.chat(
            "generator",
            messages,
            tools=specs,
            tool_choice="auto",
            extra=TOOL_EXTRA,
            max_tokens=MAX_TOKENS,
        )
        tool_calls = result.tool_calls
        call, error = parse_tool_call(tool_calls)
        raw = (
            f"{call.name}({json.dumps(call.arguments, ensure_ascii=False)})"
            if call is not None
            else (result.content or "")
        )
        attempt = _attempt(raw, call, error, tools)
        attempts.append(attempt)
        if call is not None:
            ctx.tools.record(call.name)
        if call is not None and not attempt.violations:
            break
        if i == 1 or not tool_calls:
            break
        messages.append(Message(role="assistant", content=result.content, tool_calls=tool_calls))
        messages.append(
            Message(
                role="user",
                content=_retry_message(attempt),
            )
        )

    answer: str | None = None
    if call is not None and tool_calls and not attempts[-1].violations:
        first = tool_calls[0]
        messages = [
            Message(role="user", content=sample.question),
            Message(role="assistant", content=None, tool_calls=tool_calls),
            Message(role="tool", content=STUB_RESULT, tool_call_id=first.id),
        ]
        final = await ctx.chat("generator", messages, max_tokens=MAX_TOKENS)
        answer = final.content
    return CallOutput(
        attempts=attempts,
        call=call,
        question=sample.question,
        tools=[f.name for f in tools],
        shortlist=shortlist_names,
        answer=answer,
    )


async def native_tools_5(sample: BfclSample, ctx: RunContext, res: LessonResources) -> CallOutput:
    return await _tool_loop(sample, ctx, tool_set(sample, res.pool, 5))


async def native_tools_48(sample: BfclSample, ctx: RunContext, res: LessonResources) -> CallOutput:
    return await _tool_loop(sample, ctx, tool_set(sample, res.pool, 48))


async def tool_shortlist_6(sample: BfclSample, ctx: RunContext, res: LessonResources) -> CallOutput:
    forty_eight = tool_set(sample, res.pool, 48)
    [query] = (await ctx.embedder.embed([sample.question])).vectors
    picked = shortlist(query, forty_eight, res.embeddings, 6)
    return await _tool_loop(sample, ctx, picked, shortlist_names=[f.name for f in picked])


def _estimate(name: str):
    value = ESTIMATES[name]

    def fn(_sample: BfclSample) -> Sequence[CallEstimate]:
        return value if isinstance(value, tuple) else (value,)

    return fn


VARIANTS = [
    FnVariant(
        id="prompt_only",
        version="1",
        output_type=CallOutput,
        fn=prompt_only,
        estimate_fn=_estimate("prompt_only"),
        expected_calls=1.0,
    ),
    FnVariant(
        id="json_mode",
        version="1",
        output_type=CallOutput,
        fn=json_mode,
        estimate_fn=_estimate("json_mode"),
        expected_calls=1.0,
    ),
    FnVariant(
        id="validate_retry",
        version="1",
        output_type=CallOutput,
        fn=validate_retry,
        estimate_fn=_estimate("validate_retry"),
        expected_calls=1.3,
    ),
    FnVariant(
        id="strict_validated",
        version="1",
        output_type=CallOutput,
        fn=strict_validated,
        estimate_fn=_estimate("strict_validated"),
        expected_calls=1.2,
    ),
    FnVariant(
        id="native_tools_5",
        version="1",
        output_type=CallOutput,
        fn=native_tools_5,
        estimate_fn=_estimate("native_tools_5"),
        expected_calls=2.0,
    ),
    FnVariant(
        id="native_tools_48",
        version="1",
        output_type=CallOutput,
        fn=native_tools_48,
        estimate_fn=_estimate("native_tools_48"),
        expected_calls=2.0,
    ),
    FnVariant(
        id="tool_shortlist_6",
        version="1",
        output_type=CallOutput,
        fn=tool_shortlist_6,
        estimate_fn=_estimate("tool_shortlist_6"),
        expected_calls=2.0,
    ),
]
