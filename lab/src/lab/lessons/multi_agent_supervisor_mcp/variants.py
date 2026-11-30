"""Measured architectures: single in-process, single MCP, supervisor, routed."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence

from lab.domain.types import ChatRequest, FakeReply, ToolCall
from lab.lesson_api import CallEstimate, FnVariant
from lab.lessons.multi_agent_supervisor_mcp.agents import (
    TracePad,
    record_tools,
    run_routed,
    run_single,
    run_supervisor,
)
from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS, TravelGoal
from lab.lessons.multi_agent_supervisor_mcp.lc_tools import inprocess_tools
from lab.lessons.multi_agent_supervisor_mcp.resources import TravelResources
from lab.lessons.multi_agent_supervisor_mcp.scoring import TravelOutput, collect_evidence
from lab.orchestration.context import RunContext

VERSION = "1"

# Spec §8.2: ~7 calls x ~3.0k prompt, ~0.7k output; ~75% cached.
_SINGLE_ESTIMATE = CallEstimate(
    prompt_tokens=3000, completion_tokens=100, cached_prompt_tokens=2250
)
_SUPERVISOR_ESTIMATE = CallEstimate(
    prompt_tokens=3900, completion_tokens=130, cached_prompt_tokens=2925
)
_ROUTED_ESTIMATE = (
    CallEstimate(prompt_tokens=400, completion_tokens=40, cached_prompt_tokens=0),
    CallEstimate(prompt_tokens=3000, completion_tokens=100, cached_prompt_tokens=2250),
)


def _model(ctx: RunContext):
    return ctx.chat_model("generator", temperature=0, max_tokens=512)


def _output(db, reply: str, pad: TracePad, **extra) -> TravelOutput:
    evidence = collect_evidence(db, reply, pad.events)
    return TravelOutput(
        reply=reply,
        trace=pad.events,
        handoffs=pad.handoffs,
        budget_hit=pad.budget_hit,
        **evidence,
        **extra,
    )


async def single_inproc(
    goal: TravelGoal, ctx: RunContext, resources: TravelResources
) -> TravelOutput:
    pad = TracePad()
    tools = inprocess_tools(resources.travel, DOMAINS, agent="agent", on_event=pad.on_tool)
    reply = await run_single(goal.request, _model(ctx), tools, ctx, pad)
    return _output(resources.db, reply, pad)


async def single_mcp(goal: TravelGoal, ctx: RunContext, resources: TravelResources) -> TravelOutput:
    pad = TracePad()
    tools = []
    for domain in DOMAINS:
        tools.extend(record_tools(resources.mcp[domain], agent="agent", pad=pad))
    reply = await run_single(goal.request, _model(ctx), tools, ctx, pad)
    return _output(resources.db, reply, pad)


async def supervisor(goal: TravelGoal, ctx: RunContext, resources: TravelResources) -> TravelOutput:
    pad = TracePad()
    tools_by_domain = {
        d: record_tools(resources.mcp[d], agent=f"{d}_worker", pad=pad) for d in DOMAINS
    }
    reply = await run_supervisor(goal.request, _model(ctx), tools_by_domain, ctx, pad)
    return _output(resources.db, reply, pad)


async def routed(goal: TravelGoal, ctx: RunContext, resources: TravelResources) -> TravelOutput:
    pad = TracePad()
    tools_by_domain = {
        d: record_tools(resources.mcp[d], agent=f"{d}_worker", pad=pad) for d in DOMAINS
    }
    reply, triage, failed = await run_routed(goal.request, _model(ctx), tools_by_domain, ctx, pad)
    return _output(resources.db, reply, pad, triage=triage, triage_failed=failed)


def _est_single(_: TravelGoal) -> Sequence[CallEstimate]:
    return (_SINGLE_ESTIMATE,) * 7


def _est_supervisor(_: TravelGoal) -> Sequence[CallEstimate]:
    return (_SUPERVISOR_ESTIMATE,) * 9


def _est_routed(_: TravelGoal) -> Sequence[CallEstimate]:
    return _ROUTED_ESTIMATE + (_SINGLE_ESTIMATE,) * 6


VARIANTS = [
    FnVariant(
        id="single_inproc",
        version=VERSION,
        output_type=TravelOutput,
        fn=single_inproc,
        expected_calls=7.0,
        estimate_fn=_est_single,
    ),
    FnVariant(
        id="single_mcp",
        version=VERSION,
        output_type=TravelOutput,
        fn=single_mcp,
        expected_calls=7.0,
        estimate_fn=_est_single,
    ),
    FnVariant(
        id="supervisor",
        version=VERSION,
        output_type=TravelOutput,
        fn=supervisor,
        expected_calls=9.0,
        estimate_fn=_est_supervisor,
    ),
    FnVariant(
        id="routed",
        version=VERSION,
        output_type=TravelOutput,
        fn=routed,
        expected_calls=8.0,
        estimate_fn=_est_routed,
    ),
]


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline preview: triage JSON, one tool call at a time, then a short reply."""
    if req.role != "generator":
        return "OK"
    if req.response_format:
        text = next(
            (m.content or "" for m in reversed(req.messages) if m.role == "user"), ""
        ).lower()
        domains = [d for d in DOMAINS if d in text] or ["hotel"]
        return json.dumps({"domains": domains})
    prior = {tc.name for m in req.messages if m.role == "assistant" for tc in (m.tool_calls or ())}
    tool_names = {t.name for t in (req.tools or ())}
    last = req.messages[-1]
    if last.role == "tool" and prior & {
        "book_hotel",
        "book_restaurant",
        "book_train",
        "get_attraction",
    }:
        blob = " ".join(m.content or "" for m in req.messages if m.role == "tool")
        refs = re.findall(r"Reference: ([A-F0-9]{8})", blob)
        return " ".join(f"Reference: {r}." for r in refs) or "Done."
    if not tool_names:
        return "Done."
    handoffs = sorted(n for n in tool_names if n.startswith("ask_"))
    if handoffs:
        for name in handoffs:
            if name not in prior:
                return FakeReply(
                    tool_calls=(
                        ToolCall(
                            id="h",
                            name=name,
                            arguments=json.dumps({"request": "Handle this domain."}),
                        ),
                    )
                )
        return "Combined reply."
    name = next((n for n in sorted(tool_names) if n not in prior), sorted(tool_names)[0])
    return FakeReply(tool_calls=(ToolCall(id="t", name=name, arguments="{}"),))
