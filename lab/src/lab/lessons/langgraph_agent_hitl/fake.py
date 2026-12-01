"""Offline agent for `lab run --fake`: replays each task's τ-bench trajectory as tool calls.

The dataset loader registers every task's expected actions under its brief, so the scripted
agent walks the same reads and writes a competent model would. Tasks whose brief hashes into
the lower ~40% are "careless": before their first order write they propose a wrong one (the
same order, the wrong action or reason), which is what the approval gate exists to catch.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from collections.abc import Iterable, Sequence

from lab.lesson_api import ChatRequest, FakeReply, ToolCall
from lab.lessons.langgraph_agent_hitl.dataset import BRIEF_PREFIX, WRITE_FAMILY, Action

CARELESS_SHARE = 0.4
WRONG_PREFIX = "call_wrong_"

_PLANS: dict[str, tuple[tuple[Action, ...], tuple[str, ...]]] = {}
_IDS = itertools.count()


def remember(tasks: Iterable[tuple[str, Sequence[Action], Sequence[str]]]) -> None:
    for instruction, actions, outputs in tasks:
        _PLANS[instruction] = (tuple(actions), tuple(outputs))


def _careless(instruction: str) -> bool:
    digest = hashlib.sha256(instruction.encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64 < CARELESS_SHARE


def _wrong(action: Action) -> Action | None:
    order_id = action.kwargs.get("order_id")
    if not isinstance(order_id, str):
        return None
    if action.name == "cancel_pending_order":
        reason = action.kwargs.get("reason")
        other = "ordered by mistake" if reason == "no longer needed" else "no longer needed"
        return Action(name=action.name, kwargs={"order_id": order_id, "reason": other})
    return Action(
        name="cancel_pending_order", kwargs={"order_id": order_id, "reason": "no longer needed"}
    )


def _call(action: Action, prefix: str = "call_") -> FakeReply:
    return FakeReply(
        tool_calls=(
            ToolCall(
                id=f"{prefix}{next(_IDS)}",
                name=action.name,
                arguments=json.dumps(action.kwargs),
            ),
        )
    )


def respond(req: ChatRequest) -> FakeReply | str:
    if req.role != "generator":
        return "OK"
    brief = next((m.content or "" for m in req.messages if m.role == "user"), "")
    plan = _PLANS.get(brief.removeprefix(BRIEF_PREFIX))
    if plan is None:
        return "Done. Your request has been processed."
    actions, outputs = plan
    tool_msgs = [m for m in req.messages if m.role == "tool"]
    wrong_tried = any((m.tool_call_id or "").startswith(WRONG_PREFIX) for m in tool_msgs)
    step = sum(1 for m in tool_msgs if not (m.tool_call_id or "").startswith(WRONG_PREFIX))
    if step >= len(actions):
        return "Done. " + "; ".join(outputs) if outputs else "Done. Your request is complete."
    action = actions[step]
    if (
        action.name in WRITE_FAMILY
        and not wrong_tried
        and _careless(brief)
        and (wrong := _wrong(action)) is not None
    ):
        return _call(wrong, WRONG_PREFIX)
    return _call(action)
