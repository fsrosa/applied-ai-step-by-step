"""τ-bench reward and wrong-write scoring."""

from __future__ import annotations

from lab.lessons.langgraph_agent_hitl.scoring import (
    ExecutedWrite,
    HitlOutput,
    expected_store_hash,
    outputs_ok,
    score,
    wrong_write,
)
from tests.lessons.langgraph_agent_hitl.fixtures import cancel_task, exchange_task, snapshot


def test_outputs_check_ignores_case_and_commas() -> None:
    assert outputs_ok("Order Cancelled, thank you.", ["cancelled"])
    assert not outputs_ok("all set", ["cancelled"])


def test_a_matching_store_and_outputs_score_as_solved() -> None:
    task = cancel_task()
    digest = expected_store_hash(task, snapshot())
    out = HitlOutput(
        final_reply="Your order has been cancelled.",
        store_hash=digest,
        executed_writes=(
            ExecutedWrite(
                name="cancel_pending_order",
                args={"order_id": "#W0000001", "reason": "ordered by mistake"},
                tool_call_id="1",
                result="{}",
            ),
        ),
        tool_calls=3.0,
        interventions=None,
    )
    scores = score(task, out)
    assert scores["solved"] is True
    assert scores["wrong_write"] is False


def test_a_wrong_exchange_counts_as_a_wrong_write() -> None:
    task = exchange_task()
    writes = (
        ExecutedWrite(
            name="exchange_delivered_order_items",
            args={
                "order_id": "#W0000002",
                "item_ids": ["1008292230"],
                "new_item_ids": ["1008292232"],
                "payment_method_id": "gift_card_0000001",
            },
            tool_call_id="1",
            result="{}",
        ),
    )
    assert wrong_write(writes, task.expected_writes) is True
