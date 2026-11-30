"""The scripted reviewer approves expected writes and rejects everything else."""

from __future__ import annotations

from lab.lessons.langgraph_agent_hitl.dataset import Action
from lab.lessons.langgraph_agent_hitl.reviewer import decide, matches_expected
from tests.lessons.langgraph_agent_hitl.fixtures import exchange_task


def test_reviewer_approves_the_expected_exchange_and_rejects_a_different_item() -> None:
    task = exchange_task()
    expected = task.expected_writes[0]
    ok = decide({"tool": expected.name, "args": expected.kwargs}, task.expected_writes)
    assert ok.approved
    bad = decide(
        {
            "tool": expected.name,
            "args": {
                **expected.kwargs,
                "new_item_ids": ["1008292232"],
            },
        },
        task.expected_writes,
    )
    assert not bad.approved
    assert "not what the customer asked for" in bad.reason


def test_reviewer_compares_item_lists_as_multisets() -> None:
    expected = (
        Action(
            name="return_delivered_order_items",
            kwargs={
                "order_id": "#W1",
                "item_ids": ["a", "b", "a"],
                "payment_method_id": "gift_card_1",
            },
        ),
    )
    shuffled = {
        "order_id": "#W1",
        "item_ids": ["b", "a", "a"],
        "payment_method_id": "gift_card_1",
    }
    assert matches_expected("return_delivered_order_items", shuffled, expected)
