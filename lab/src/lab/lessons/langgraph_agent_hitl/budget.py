"""Step budget and error-cap routing: fail into a handoff, not into an exception."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lab.lessons.langgraph_agent_hitl.retail_tools import WRITE_TOOLS

END = "__end__"
GIVE_UP = "give_up"
APPROVAL = "approval"
READ_TOOLS = "read_tools"
WRITE_TOOLS_NODE = "write_tools"


def summarize_progress(messages: Sequence[Any]) -> str:
    """Deterministic handoff note: authenticated user, orders touched, pending write intent."""
    user_id: str | None = None
    orders: list[str] = []
    pending: str | None = None
    for msg in messages:
        name = getattr(msg, "name", None) or ""
        content = str(getattr(msg, "content", "") or "")
        tool_calls = getattr(msg, "tool_calls", None) or []
        if (
            name in {"find_user_id_by_email", "find_user_id_by_name_zip"}
            and content
            and not content.startswith("Error")
        ):
            user_id = content.strip().strip('"')
        for call in tool_calls:
            args = call.get("args") if isinstance(call, dict) else getattr(call, "args", {})
            args = args or {}
            call_name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
            if "user_id" in args and isinstance(args["user_id"], str):
                user_id = args["user_id"]
            if "order_id" in args and isinstance(args["order_id"], str):
                oid = args["order_id"]
                if oid not in orders:
                    orders.append(oid)
            if call_name in WRITE_TOOLS:
                pending = f"{call_name}({', '.join(f'{k}={v!r}' for k, v in sorted(args.items()))})"
    parts = [
        f"user={user_id or 'unknown'}",
        f"orders={','.join(orders) or 'none'}",
        f"pending={pending or 'none'}",
    ]
    return "; ".join(parts)


def route(
    state: Mapping[str, Any],
    *,
    approval: bool,
    max_turns: int | None,
    max_tool_errors: int,
) -> str:
    """Where the agent node goes next. Budgets beat tool routing."""
    turns = int(state.get("turns") or 0)
    tool_errors = int(state.get("tool_errors") or 0)
    if max_turns is not None and turns >= max_turns:
        return GIVE_UP
    if tool_errors >= max_tool_errors:
        return GIVE_UP
    messages = state.get("messages") or []
    if not messages:
        return END
    last = messages[-1]
    calls = getattr(last, "tool_calls", None) or []
    if not calls:
        return END
    call = calls[0]
    name = call.get("name") if isinstance(call, dict) else getattr(call, "name", "")
    if name in WRITE_TOOLS:
        return APPROVAL if approval else WRITE_TOOLS_NODE
    return READ_TOOLS
