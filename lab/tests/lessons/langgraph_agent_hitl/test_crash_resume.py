"""Crash after first write, then resume from a reopened SQLite saver."""

from __future__ import annotations

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from lab.lessons.langgraph_agent_hitl.crash import SimulatedCrash
from lab.lessons.langgraph_agent_hitl.dataset import wrap_brief
from lab.lessons.langgraph_agent_hitl.graph import (
    LAB_ADDENDUM,
    GraphOptions,
    build_graph,
    initial_state,
)
from tests.lessons.langgraph_agent_hitl.fixtures import cancel_task, snapshot


class ScriptedModel:
    def __init__(self, replies: list[AIMessage]) -> None:
        self._replies = list(replies)

    async def ainvoke(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        del messages, kwargs
        if not self._replies:
            return AIMessage(content="Done.")
        return self._replies.pop(0)


@pytest.mark.asyncio
async def test_crash_then_resume_absorbs_the_replayed_write(tmp_path: Path) -> None:
    task = cancel_task()
    store = snapshot().fresh()
    db = tmp_path / "ckpt.sqlite"
    model = ScriptedModel(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "cancel_pending_order",
                        "args": {"order_id": "#W0000001", "reason": "ordered by mistake"},
                        "id": "w1",
                    }
                ],
            ),
            AIMessage(content="Your order has been cancelled."),
        ]
    )
    cfg = {"configurable": {"thread_id": "crash-1"}, "recursion_limit": 50}

    async with AsyncSqliteSaver.from_conn_string(str(db)) as saver:
        await saver.setup()
        bundle = build_graph(
            model=model,
            store=store,
            options=GraphOptions(crash=True),
            system_prompt="policy" + LAB_ADDENDUM,
            checkpointer=saver,
        )
        with pytest.raises(SimulatedCrash):
            await bundle.app.ainvoke(initial_state(wrap_brief(task.instruction)), cfg)
        assert store.data["orders"]["#W0000001"]["status"] == "cancelled"
        assert len(bundle.acc.executed_writes) == 1

    # Reopen the saver from disk and resume the same thread.
    async with AsyncSqliteSaver.from_conn_string(str(db)) as saver2:
        await saver2.setup()
        model2 = ScriptedModel([AIMessage(content="Your order has been cancelled.")])
        bundle2 = build_graph(
            model=model2,
            store=store,
            options=GraphOptions(crash=False),
            system_prompt="policy" + LAB_ADDENDUM,
            checkpointer=saver2,
        )
        # Carry prior write accounting; the resume re-runs write_tools.
        bundle2.acc.executed_writes = list(bundle.acc.executed_writes)
        out = await bundle2.app.ainvoke(None, cfg)
        assert bundle2.acc.dedup_hits >= 1
        assert store.data["orders"]["#W0000001"]["status"] == "cancelled"
        # One effective write: only the first commit changed the store.
        effective = [w for w in bundle2.acc.executed_writes if not w.replayed]
        assert len(effective) == 1
        assert "cancelled" in str(out["messages"][-1].content).lower()
