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


_DOMAIN_WORDS: dict[str, tuple[str, ...]] = {
    "restaurant": ("restaurant", "food", "eat", "dine"),
    "hotel": ("hotel", "guesthouse", "place to stay", "stay"),
    "attraction": ("attraction", "museum", "college", "park", "theatre", "cinema", "visit"),
    "train": ("train",),
}
_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _requested(text: str) -> list[str]:
    lowered = text.lower()
    return [d for d in DOMAINS if any(w in lowered for w in _DOMAIN_WORDS[d])] or ["hotel"]


def _train_args(text: str) -> dict[str, str] | None:
    lowered = text.lower()
    route = re.search(r"from ([a-z ]+?) to ([a-z ]+?)(?:[.,]| on | and | leaving| arriv)", lowered)
    day = next((d for d in _DAYS if d in lowered), None)
    if route is None or day is None:
        return None
    return {"departure": route.group(1).strip(), "destination": route.group(2).strip(), "day": day}


def _plan(domain: str, request: str, results: Sequence[str]) -> ToolCall | None:
    """Search, then look up the first match: the next call given this domain's results."""
    if not results:
        if domain == "train":
            args = _train_args(request)
            return (
                None
                if args is None
                else ToolCall(id="", name="find_trains", arguments=json.dumps(args))
            )
        return ToolCall(id="", name=f"find_{domain}s", arguments="{}")
    if domain == "train" or len(results) > 1:
        return None
    try:
        first = json.loads(results[0])["results"][0]["name"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    return ToolCall(id="", name=f"get_{domain}", arguments=json.dumps({"name": first}))


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline preview: triage JSON; workers and the single agent search each requested domain
    and look up the first match; the supervisor hands off to every worker, then combines."""
    if req.role != "generator":
        return "OK"
    request = next((m.content or "" for m in req.messages if m.role == "user"), "")
    if req.response_format:
        return json.dumps({"domains": _requested(request)})
    tool_names = {t.name for t in (req.tools or ())}
    if not tool_names:
        return "Done."
    prior = {tc.name for m in req.messages if m.role == "assistant" for tc in (m.tool_calls or ())}
    handoffs = sorted(n for n in tool_names if n.startswith("ask_"))
    if handoffs:
        for name in handoffs:
            if name not in prior:
                return FakeReply(
                    tool_calls=(
                        ToolCall(
                            id=f"call_{name}",
                            name=name,
                            arguments=json.dumps({"request": "Handle this domain."}),
                        ),
                    )
                )
        return "Combined reply."
    calls = {tc.id: tc.name for m in req.messages if m.role == "assistant" for tc in m.tool_calls}
    results: dict[str, list[str]] = {}
    for m in req.messages:
        if m.role == "tool" and not (m.content or "").startswith("Error"):
            name = calls.get(m.tool_call_id or "", m.name or "")
            domain = name.split("_", 1)[-1].removesuffix("s")
            results.setdefault(domain, []).append(m.content or "")
    domains = [d for d in _requested(request) if f"find_{d}s" in tool_names] or [
        d for d in DOMAINS if f"find_{d}s" in tool_names
    ]
    for domain in domains:
        call = _plan(domain, request, results.get(domain, []))
        if call is not None and len(calls) < 8:
            step = len(calls)
            return FakeReply(tool_calls=(call.model_copy(update={"id": f"call_{step}"}),))
    names = []
    for found in results.values():
        try:
            names.append(
                json.loads(found[-1]).get("name") or json.loads(found[0])["results"][0]["name"]
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            continue
    return "Here is what I found: " + "; ".join(names) + "." if names else "Done."
