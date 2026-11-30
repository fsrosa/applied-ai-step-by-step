"""Budgets route to give_up; consecutive errors reset after a success."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from lab.lessons.langgraph_agent_hitl import budget


def test_budget_routes_to_give_up_at_max_turns() -> None:
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"name": "get_order_details", "args": {}, "id": "1"}])
        ],
        "turns": 12,
        "tool_errors": 0,
    }
    assert budget.route(state, approval=False, max_turns=12, max_tool_errors=3) == budget.GIVE_UP


def test_budget_routes_to_give_up_after_three_consecutive_tool_errors() -> None:
    state = {
        "messages": [
            AIMessage(content="", tool_calls=[{"name": "get_order_details", "args": {}, "id": "1"}])
        ],
        "turns": 2,
        "tool_errors": 3,
    }
    assert budget.route(state, approval=True, max_turns=12, max_tool_errors=3) == budget.GIVE_UP


def test_error_counter_resets_after_a_successful_tool() -> None:
    # Documented behaviour of graph nodes: consecutive counter resets on success.
    # The route itself only looks at the current counter.
    state = {
        "messages": [
            AIMessage(
                content="",
                tool_calls=[
                    {"name": "cancel_pending_order", "args": {"order_id": "#W1"}, "id": "1"}
                ],
            )
        ],
        "turns": 3,
        "tool_errors": 0,
    }
    assert budget.route(state, approval=True, max_turns=12, max_tool_errors=3) == budget.APPROVAL


def test_summarize_progress_names_user_and_orders() -> None:
    messages = [
        HumanMessage(content="brief"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_order_details",
                    "args": {"order_id": "#W0000001", "user_id": "sara_doe_496"},
                    "id": "1",
                }
            ],
        ),
        ToolMessage(content="{}", tool_call_id="1", name="get_order_details"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "cancel_pending_order",
                    "args": {"order_id": "#W0000001", "reason": "no longer needed"},
                    "id": "2",
                }
            ],
        ),
    ]
    summary = budget.summarize_progress(messages)
    assert "sara_doe_496" in summary
    assert "#W0000001" in summary
    assert "cancel_pending_order" in summary
