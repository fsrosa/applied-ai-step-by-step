"""Write tools are idempotent; error strings match the pending/delivered checks."""

from __future__ import annotations

from lab.lessons.langgraph_agent_hitl.retail_tools import run_tool
from lab.lessons.langgraph_agent_hitl.scoring import expected_store_hash
from lab.lessons.langgraph_agent_hitl.store import store_hash
from tests.lessons.langgraph_agent_hitl.fixtures import cancel_task, exchange_task, snapshot


def test_replaying_expected_actions_changes_the_store_hash() -> None:
    task = cancel_task()
    snap = snapshot()
    before = store_hash(snap.fresh().data)
    after = expected_store_hash(task, snap)
    assert before != after
    assert after == task.expected_hash


def test_a_wrong_exchange_does_not_reproduce_the_expected_hash() -> None:
    task = exchange_task()
    store = snapshot().fresh()
    # Wrong replacement item.
    run_tool(
        store,
        "exchange_delivered_order_items",
        {
            "order_id": "#W0000002",
            "item_ids": ["1008292230"],
            "new_item_ids": ["1008292232"],
            "payment_method_id": "gift_card_0000001",
        },
        idempotency_key="wrong",
    )
    assert store_hash(store.data) != task.expected_hash


def test_write_with_same_idempotency_key_is_applied_once() -> None:
    store = snapshot().fresh()
    args = {"order_id": "#W0000001", "reason": "ordered by mistake"}
    first = run_tool(store, "cancel_pending_order", args, idempotency_key="k1")
    status_after = store.data["orders"]["#W0000001"]["status"]
    second = run_tool(store, "cancel_pending_order", args, idempotency_key="k1")
    assert first.ok and second.replayed
    assert first.result == second.result
    assert store.data["orders"]["#W0000001"]["status"] == status_after


def test_non_pending_order_cannot_be_cancelled() -> None:
    store = snapshot().fresh()
    out = run_tool(
        store,
        "cancel_pending_order",
        {"order_id": "#W0000002", "reason": "no longer needed"},
        idempotency_key="x",
    )
    assert out.result == "Error: non-pending order cannot be cancelled"
