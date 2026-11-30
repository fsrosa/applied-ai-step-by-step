"""Offline graph paths with a scripted FakeGateway tool-call sequence."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from lab.lessons.langgraph_agent_hitl.dataset import wrap_brief
from lab.lessons.langgraph_agent_hitl.graph import (
    LAB_ADDENDUM,
    GraphOptions,
    build_graph,
    final_reply_from_state,
    initial_state,
)
from lab.lessons.langgraph_agent_hitl.reviewer import decide
from tests.lessons.langgraph_agent_hitl.fixtures import cancel_task, snapshot


class ScriptedModel:
    """Minimal async chat model stand-in: returns the next scripted AIMessage."""

    def __init__(self, replies: list[AIMessage]) -> None:
        self._replies = list(replies)
        self.calls = 0

    async def ainvoke(self, messages: Any, **kwargs: Any) -> AIMessage:
        del messages, kwargs
        if not self._replies:
            return AIMessage(content="Done. Order cancelled.")
        self.calls += 1
        return self._replies.pop(0)


def _tc(name: str, args: dict[str, Any], call_id: str = "c1") -> dict[str, Any]:
    return {"name": name, "args": args, "id": call_id}


@pytest.mark.asyncio
async def test_approval_rejects_then_accepts_a_corrected_write() -> None:
    task = cancel_task()
    store = snapshot().fresh()
    model = ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    _tc(
                        "cancel_pending_order",
                        {"order_id": "#W0000001", "reason": "no longer needed"},
                        "w1",
                    )
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    _tc(
                        "cancel_pending_order",
                        {"order_id": "#W0000001", "reason": "ordered by mistake"},
                        "w2",
                    )
                ],
            ),
            AIMessage(content="Your order has been cancelled."),
        ]
    )
    bundle = build_graph(
        model=model,
        store=store,
        options=GraphOptions(approval=True),
        system_prompt="policy" + LAB_ADDENDUM,
        checkpointer=InMemorySaver(),
    )
    cfg = {"configurable": {"thread_id": "t-approve"}, "recursion_limit": 50}
    out = await bundle.app.ainvoke(initial_state(wrap_brief(task.instruction)), cfg)
    assert "__interrupt__" in out
    pending = out["__interrupt__"][0].value
    decision = decide(pending, task.expected_writes)
    assert not decision.approved
    out = await bundle.app.ainvoke(
        Command(resume={"approved": decision.approved, "reason": decision.reason}), cfg
    )
    assert "__interrupt__" in out
    pending = out["__interrupt__"][0].value
    decision = decide(pending, task.expected_writes)
    assert decision.approved
    out = await bundle.app.ainvoke(Command(resume={"approved": True, "reason": "Approved."}), cfg)
    assert bundle.acc.interventions == 1
    assert len(bundle.acc.executed_writes) == 1
    assert store.data["orders"]["#W0000001"]["status"] == "cancelled"
    assert "cancelled" in final_reply_from_state(out["messages"]).lower()


@pytest.mark.asyncio
async def test_budget_six_with_a_looping_model_hands_off() -> None:
    store = snapshot().fresh()
    # Always ask for the same failing read → error cap / turn budget.
    looping = ScriptedModel(
        [
            AIMessage(
                content="", tool_calls=[_tc("get_order_details", {"order_id": "#MISSING"}, f"r{i}")]
            )
            for i in range(20)
        ]
    )
    bundle = build_graph(
        model=looping,
        store=store,
        options=GraphOptions(approval=True, max_turns=6, max_tool_errors=3),
        system_prompt="policy",
        checkpointer=InMemorySaver(),
    )
    cfg = {"configurable": {"thread_id": "t-budget"}, "recursion_limit": 50}
    out = await bundle.app.ainvoke(initial_state(wrap_brief("help")), cfg)
    assert bundle.acc.stop_reason in {"budget", "error_cap"}
    assert bundle.acc.give_up_summary is not None
    text = final_reply_from_state(out["messages"])
    assert "human" in text.lower() or "Transfer" in text
