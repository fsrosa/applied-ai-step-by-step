"""Explicit LangGraph StateGraph shared by every variant; options only toggle features."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from typing_extensions import TypedDict

from lab.lessons.langgraph_agent_hitl import budget
from lab.lessons.langgraph_agent_hitl.crash import CrashAfterFirstWrite
from lab.lessons.langgraph_agent_hitl.retail_tools import (
    READ_TOOLS,
    TRANSFER,
    WRITE_TOOLS,
    ToolOutcome,
    run_tool,
)
from lab.lessons.langgraph_agent_hitl.scoring import ExecutedWrite
from lab.lessons.langgraph_agent_hitl.store import RetailStore

LAB_ADDENDUM = (
    "\n\n## Lab single-shot rules\n"
    "The customer will not reply. Treat the brief as their complete request. Do not ask"
    " follow-up questions. Finish with a reply to the customer. Consequential write actions are"
    " confirmed by the approval system when one exists; otherwise act directly."
)


@dataclass
class GraphOptions:
    approval: bool = False
    crash: bool = False
    max_turns: int | None = None  # None: no budget; recursion_limit still applies
    max_tool_errors: int = 3
    recursion_limit: int = 50


@dataclass
class RunAccumulator:
    """Mutable side channel the nodes fill; the variant reads it after ainvoke."""

    executed_writes: list[ExecutedWrite] = field(default_factory=list)
    tool_calls: int = 0
    interventions: int = 0
    dedup_hits: int = 0
    tool_errors_total: int = 0
    stop_reason: Literal["final", "budget", "error_cap", "recursion_limit"] = "final"
    give_up_summary: str | None = None
    pending_proposals: list[dict[str, Any]] = field(default_factory=list)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    turns: int
    tool_errors: int  # consecutive; reset after a successful tool call


@dataclass
class GraphBundle:
    """Compiled graph plus the runtime objects the variant drives."""

    app: Any
    store: RetailStore
    acc: RunAccumulator
    crash_hook: CrashAfterFirstWrite | None
    options: GraphOptions
    system_prompt: str


def _call_args(call: Any) -> dict[str, Any]:
    if isinstance(call, dict):
        args = call.get("args") or {}
        return dict(args) if isinstance(args, dict) else {}
    args = getattr(call, "args", None) or {}
    return dict(args) if isinstance(args, dict) else {}


def _call_name(call: Any) -> str:
    return str(call.get("name") if isinstance(call, dict) else getattr(call, "name", ""))


def _call_id(call: Any) -> str:
    return str(call.get("id") if isinstance(call, dict) else getattr(call, "id", "") or "call")


def build_graph(
    *,
    model: Any,
    store: RetailStore,
    options: GraphOptions,
    system_prompt: str,
    checkpointer: Any | None = None,
) -> GraphBundle:
    """Build and compile the shared graph. `model` is already tool-bound."""
    acc = RunAccumulator()
    crash_hook = CrashAfterFirstWrite() if options.crash else None

    async def agent_node(state: AgentState) -> dict[str, Any]:
        messages = list(state["messages"])
        if not messages or not isinstance(messages[0], SystemMessage):
            messages = [SystemMessage(content=system_prompt), *messages]
        reply = await model.ainvoke(messages)
        calls = getattr(reply, "tool_calls", None) or []
        if calls:
            acc.tool_calls += len(calls)
        return {"messages": [reply], "turns": int(state.get("turns") or 0) + 1}

    def _apply_tool(call: Any) -> tuple[ToolMessage, ToolOutcome | None]:
        name, args, call_id = _call_name(call), _call_args(call), _call_id(call)
        key = call_id if name in WRITE_TOOLS else None
        outcome = run_tool(store, name, args, idempotency_key=key)
        if outcome.replayed:
            acc.dedup_hits += 1
        if name in WRITE_TOOLS and outcome.ok:
            acc.executed_writes.append(
                ExecutedWrite(
                    name=name,
                    args=args,
                    tool_call_id=call_id,
                    result=outcome.result,
                    replayed=outcome.replayed,
                )
            )
            if crash_hook is not None and not outcome.replayed:
                crash_hook.after_successful_write(name)
        return ToolMessage(content=outcome.result, tool_call_id=call_id, name=name), outcome

    def _error_update(state: AgentState, outcomes: Sequence[ToolOutcome | None]) -> dict[str, Any]:
        consecutive = int(state.get("tool_errors") or 0)
        for outcome in outcomes:
            if outcome is None:
                continue
            if outcome.ok:
                consecutive = 0
            else:
                consecutive += 1
                acc.tool_errors_total += 1
        return {"tool_errors": consecutive}

    async def read_tools_node(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None) or []
        messages: list[ToolMessage] = []
        outcomes: list[ToolOutcome | None] = []
        for call in calls:
            name = _call_name(call)
            if name in WRITE_TOOLS:
                # Should not happen when routing is correct; reject rather than mutate.
                msg = ToolMessage(
                    content="Error: write tools must go through the approval path",
                    tool_call_id=_call_id(call),
                    name=name,
                )
                messages.append(msg)
                outcomes.append(None)
                continue
            msg, outcome = _apply_tool(call)
            messages.append(msg)
            outcomes.append(outcome)
        return {"messages": messages, **_error_update(state, outcomes)}

    async def write_tools_node(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None) or []
        # Prefer the call that approval just cleared; otherwise the last AI tool calls.
        write_calls = [c for c in calls if _call_name(c) in WRITE_TOOLS]
        if not write_calls and isinstance(last, ToolMessage):
            # After a resume that jumped here, look further back for the AIMessage.
            for msg in reversed(state["messages"]):
                tc = getattr(msg, "tool_calls", None) or []
                write_calls = [c for c in tc if _call_name(c) in WRITE_TOOLS]
                if write_calls:
                    break
        messages: list[ToolMessage] = []
        outcomes: list[ToolOutcome | None] = []
        for call in write_calls[:1]:  # parallel_tool_calls=False: one write per turn
            msg, outcome = _apply_tool(call)
            messages.append(msg)
            outcomes.append(outcome)
        return {"messages": messages, **_error_update(state, outcomes)}

    async def approval_node(state: AgentState) -> Command[Any]:
        last = state["messages"][-1]
        calls = getattr(last, "tool_calls", None) or []
        write_calls = [c for c in calls if _call_name(c) in WRITE_TOOLS]
        if not write_calls:
            return Command(goto="agent")
        call = write_calls[0]
        pending = {"tool": _call_name(call), "args": _call_args(call), "id": _call_id(call)}
        acc.pending_proposals.append(pending)
        decision = interrupt(pending)
        approved = bool(decision.get("approved")) if isinstance(decision, dict) else False
        reason = (
            str(decision.get("reason", ""))
            if isinstance(decision, dict)
            else "Not approved: this is not what the customer asked for."
        )
        if approved:
            return Command(goto="write_tools")
        acc.interventions += 1
        rejected = ToolMessage(
            content=f"Rejected by reviewer: {reason}",
            tool_call_id=_call_id(call),
            name=_call_name(call),
        )
        return Command(goto="agent", update={"messages": [rejected], "tool_errors": 0})

    async def give_up_node(state: AgentState) -> dict[str, Any]:
        summary = budget.summarize_progress(state["messages"])
        acc.give_up_summary = summary
        turns = int(state.get("turns") or 0)
        errors = int(state.get("tool_errors") or 0)
        if options.max_turns is not None and turns >= options.max_turns:
            acc.stop_reason = "budget"
        elif errors >= options.max_tool_errors:
            acc.stop_reason = "error_cap"
        else:
            acc.stop_reason = "budget"
        note = run_tool(store, TRANSFER, {"summary": summary}).result
        return {
            "messages": [
                AIMessage(
                    content=f"Transferring to a human agent. Summary: {summary}. {note}",
                    name=TRANSFER,
                )
            ]
        }

    def route_from_agent(state: AgentState) -> str:
        return budget.route(
            state,
            approval=options.approval,
            max_turns=options.max_turns,
            max_tool_errors=options.max_tool_errors,
        )

    graph: StateGraph[AgentState] = StateGraph(AgentState)
    graph.add_node("agent", agent_node)
    graph.add_node("read_tools", read_tools_node)
    graph.add_node("write_tools", write_tools_node)
    graph.add_node("approval", approval_node)
    graph.add_node("give_up", give_up_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        route_from_agent,
        {
            budget.READ_TOOLS: "read_tools",
            budget.WRITE_TOOLS_NODE: "write_tools",
            budget.APPROVAL: "approval",
            budget.GIVE_UP: "give_up",
            budget.END: END,
        },
    )
    graph.add_edge("read_tools", "agent")
    graph.add_edge("write_tools", "agent")
    graph.add_edge("give_up", END)

    compile_kwargs: dict[str, Any] = {}
    if checkpointer is not None:
        compile_kwargs["checkpointer"] = checkpointer
    app = graph.compile(**compile_kwargs)
    return GraphBundle(
        app=app,
        store=store,
        acc=acc,
        crash_hook=crash_hook,
        options=options,
        system_prompt=system_prompt,
    )


def initial_state(brief: str) -> AgentState:
    return {"messages": [HumanMessage(content=brief)], "turns": 0, "tool_errors": 0}


def tool_schemas_for_bind() -> list[dict[str, Any]]:
    """OpenAI tool dicts for `bind_tools` (schemas already include the function wrapper)."""
    from lab.lessons.langgraph_agent_hitl.retail_tools import TOOL_SCHEMAS

    return list(TOOL_SCHEMAS)


def final_reply_from_state(messages: Sequence[BaseMessage]) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and not (getattr(msg, "tool_calls", None) or []):
            content = msg.content
            if isinstance(content, str):
                return content
            return json.dumps(content)
    return ""


__all__ = [
    "END",
    "LAB_ADDENDUM",
    "READ_TOOLS",
    "WRITE_TOOLS",
    "AgentState",
    "GraphBundle",
    "GraphOptions",
    "RunAccumulator",
    "build_graph",
    "final_reply_from_state",
    "initial_state",
    "tool_schemas_for_bind",
]
