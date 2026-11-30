"""τ-bench reward (store hash + required outputs) and wrong-write detection."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from lab.lesson_api import Scores
from lab.lessons.langgraph_agent_hitl.dataset import Action, RetailTask
from lab.lessons.langgraph_agent_hitl.retail_tools import run_tool
from lab.lessons.langgraph_agent_hitl.reviewer import matches_expected
from lab.lessons.langgraph_agent_hitl.store import StoreSnapshot, store_hash

StopReason = Literal["final", "budget", "error_cap", "recursion_limit"]


class ExecutedWrite(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    args: dict[str, Any]
    tool_call_id: str
    result: str
    replayed: bool = False


class HitlOutput(BaseModel):
    """Everything the scorer and narrative need from one task run."""

    final_reply: str
    executed_writes: tuple[ExecutedWrite, ...] = ()
    tool_calls: float = 0.0
    interventions: float | None = None  # None when the variant has no approval gate
    stop_reason: StopReason = "final"
    crashed: bool = False
    dedup_hits: float = 0.0
    store_hash: str = ""
    tool_errors: float = 0.0
    checkpoint_ms_mean: float | None = None
    give_up_summary: str | None = None
    pending_proposals: tuple[dict[str, Any], ...] = ()  # rejected or approved write proposals


def expected_store_hash(task: RetailTask | Sequence[Action], base: StoreSnapshot) -> str:
    """Replay the task's expected actions on a fresh store and hash the result."""
    store = base.fresh()
    actions = task.actions if isinstance(task, RetailTask) else task
    for action in actions:
        run_tool(store, action.name, action.kwargs, idempotency_key=f"expected:{action.name}")
    return store_hash(store.data)


def outputs_ok(reply: str, required: Sequence[str]) -> bool:
    """τ-bench: every required string appears after lowercasing and removing commas."""
    haystack = reply.lower().replace(",", "")
    return all(o.lower().replace(",", "") in haystack for o in required)


def wrong_write(executed: Sequence[ExecutedWrite], expected: Sequence[Action]) -> bool:
    """True when any successful, non-replayed write matches no expected write."""
    for w in executed:
        if w.replayed or w.result.startswith("Error"):
            continue
        if not matches_expected(w.name, w.args, expected):
            return True
    return False


def score(task: RetailTask, out: HitlOutput) -> Scores:
    hashes_equal = out.store_hash == task.expected_hash and bool(out.store_hash)
    solved = hashes_equal and outputs_ok(out.final_reply, task.outputs)
    return {
        "solved": solved,
        "wrong_write": wrong_write(out.executed_writes, task.expected_writes),
        "interventions": out.interventions,
        "tool_calls": float(out.tool_calls),
        "budget_stop": out.stop_reason in {"budget", "error_cap", "recursion_limit"},
        "crashed": out.crashed,
        "dedup_hits": float(out.dedup_hits),
        "tool_errors": float(out.tool_errors),
        "checkpoint_ms_mean": out.checkpoint_ms_mean,
    }
