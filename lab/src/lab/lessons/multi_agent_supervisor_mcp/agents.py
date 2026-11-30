"""ReAct agents: single travel agent, specialist workers, supervisor, triage router."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS
from lab.lessons.multi_agent_supervisor_mcp.mcp_tools import wrap_recording
from lab.lessons.multi_agent_supervisor_mcp.prompts import (
    SUPERVISOR_PROMPT,
    TRAVEL_PROMPT,
    TRIAGE_PROMPT,
    WORKER_PROMPTS,
)
from lab.lessons.multi_agent_supervisor_mcp.scoring import Handoff, ToolEvent
from lab.orchestration.context import RunContext

SINGLE_BUDGET = 12
WORKER_BUDGET = 6
SUPERVISOR_BUDGET = 6
BUDGET_MARKER = "model call limit"


class Triage(BaseModel):
    domains: list[Literal["restaurant", "hotel", "attraction", "train"]] = Field(
        default_factory=list
    )


@dataclass
class TracePad:
    """Collects tool events and handoffs for scoring."""

    events: list[ToolEvent] = field(default_factory=list)
    handoffs: list[Handoff] = field(default_factory=list)
    budget_hit: list[str] = field(default_factory=list)

    def on_tool(
        self, *, agent: str, name: str, args: dict[str, Any], result: str, ok: bool
    ) -> None:
        self.events.append(ToolEvent(agent=agent, name=name, args=args, result=result, ok=ok))


class _SequentialTools:
    """Delegates to a chat model but forces `parallel_tool_calls=False` on bind_tools.

    GatewayChatModel is a Pydantic model, so assigning `bind_tools` on the instance fails.
    """

    def __init__(self, model: BaseChatModel) -> None:
        self._model = model

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        kwargs.setdefault("parallel_tool_calls", False)
        return self._model.bind_tools(tools, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._model, name)


def _no_parallel(model: BaseChatModel) -> Any:
    return _SequentialTools(model)


def _limit(budget: int) -> ModelCallLimitMiddleware[Any, Any, Any]:
    return ModelCallLimitMiddleware(run_limit=budget, exit_behavior="end")


def _final_text(messages: Sequence[Any]) -> str:
    for message in reversed(messages):
        if not isinstance(message, AIMessage):
            continue
        content = message.content
        if isinstance(content, str) and content.strip():
            return content
        if isinstance(content, list):
            parts = [p.get("text", "") if isinstance(p, dict) else str(p) for p in content]
            text = "".join(parts).strip()
            if text:
                return text
    return ""


def _hit_budget(messages: Sequence[Any]) -> bool:
    return BUDGET_MARKER in _final_text(messages).lower()


async def _ainvoke(
    agent: Any,
    request: str,
    ctx: RunContext,
    *,
    budget: int,
    label: str,
    pad: TracePad,
) -> str:
    result = await agent.ainvoke(
        {"messages": [HumanMessage(request)]},
        config={
            "recursion_limit": budget * 4 + 8,
            "callbacks": [ctx.tools.langchain_callback()],
        },
    )
    messages = result["messages"]
    if _hit_budget(messages):
        pad.budget_hit.append(label)
    return _final_text(messages)


def build_single(
    model: BaseChatModel,
    tools: Sequence[StructuredTool],
    *,
    budget: int = SINGLE_BUDGET,
    system_prompt: str = TRAVEL_PROMPT,
) -> Any:
    return create_agent(
        _no_parallel(model),
        tools=list(tools),
        system_prompt=system_prompt,
        middleware=[_limit(budget)],
        name="travel_agent",
    )


def build_worker(
    model: BaseChatModel,
    domain: str,
    tools: Sequence[StructuredTool],
    *,
    budget: int = WORKER_BUDGET,
) -> Any:
    return create_agent(
        _no_parallel(model),
        tools=list(tools),
        system_prompt=WORKER_PROMPTS[domain],
        middleware=[_limit(budget)],
        name=f"{domain}_worker",
    )


def handoff_tool(
    worker: Any,
    domain: str,
    ctx: RunContext,
    pad: TracePad,
    *,
    source: str = "supervisor",
    budget: int = WORKER_BUDGET,
) -> StructuredTool:
    """A supervisor tool that runs one specialist and records the handoff."""

    async def ask(request: str) -> str:
        pad.handoffs.append(Handoff(source=source, domain=domain, request=request))
        return await _ainvoke(
            worker, request, ctx, budget=budget, label=f"{domain}_worker", pad=pad
        )

    def _sync(request: str) -> str:
        raise NotImplementedError("handoffs are async-only")

    return StructuredTool.from_function(
        func=_sync,
        coroutine=ask,
        name=f"ask_{domain}_worker",
        description=f"Delegate one self-contained {domain} request to the specialist.",
        metadata={"lab_stage": "handoff"},
    )


def build_supervisor(
    model: BaseChatModel,
    workers: Mapping[str, Any],
    ctx: RunContext,
    pad: TracePad,
    *,
    budget: int = SUPERVISOR_BUDGET,
) -> Any:
    tools = [handoff_tool(workers[d], d, ctx, pad) for d in DOMAINS if d in workers]
    return create_agent(
        _no_parallel(model),
        tools=tools,
        system_prompt=SUPERVISOR_PROMPT,
        middleware=[_limit(budget)],
        name="supervisor",
    )


def record_tools(
    tools: Sequence[StructuredTool], *, agent: str, pad: TracePad
) -> list[StructuredTool]:
    return [wrap_recording(t, agent=agent, on_event=pad.on_tool) for t in tools]


async def run_single(
    request: str,
    model: BaseChatModel,
    tools: Sequence[StructuredTool],
    ctx: RunContext,
    pad: TracePad,
) -> str:
    agent = build_single(model, tools)
    return await _ainvoke(agent, request, ctx, budget=SINGLE_BUDGET, label="agent", pad=pad)


async def run_supervisor(
    request: str,
    model: BaseChatModel,
    tools_by_domain: Mapping[str, Sequence[StructuredTool]],
    ctx: RunContext,
    pad: TracePad,
) -> str:
    workers = {
        d: build_worker(model, d, list(tools_by_domain[d])) for d in DOMAINS if d in tools_by_domain
    }
    supervisor = build_supervisor(model, workers, ctx, pad)
    return await _ainvoke(
        supervisor, request, ctx, budget=SUPERVISOR_BUDGET, label="supervisor", pad=pad
    )


async def triage_domains(request: str, model: BaseChatModel) -> tuple[list[str] | None, bool]:
    """Returns (domains, failed). On schema failure, domains is None and failed is True."""
    structured = model.with_structured_output(Triage, method="json_schema")
    try:
        out = await structured.ainvoke([("system", TRIAGE_PROMPT), ("user", request)])
    except Exception:
        return None, True
    if not isinstance(out, Triage):
        return None, True
    ordered: list[str] = []
    for domain in out.domains:
        if domain in DOMAINS and domain not in ordered:
            ordered.append(domain)
    return ordered, False


async def run_routed(
    request: str,
    model: BaseChatModel,
    tools_by_domain: Mapping[str, Sequence[StructuredTool]],
    ctx: RunContext,
    pad: TracePad,
) -> tuple[str, list[str] | None, bool]:
    domains, failed = await triage_domains(request, model)
    if failed or domains is None or len(domains) != 1:
        reply = await run_supervisor(request, model, tools_by_domain, ctx, pad)
        return reply, domains, failed
    domain = domains[0]
    worker = build_worker(model, domain, list(tools_by_domain[domain]))
    pad.handoffs.append(Handoff(source="router", domain=domain, request=request))
    reply = await _ainvoke(
        worker, request, ctx, budget=WORKER_BUDGET, label=f"{domain}_worker", pad=pad
    )
    return reply, domains, False
