"""Lesson `langgraph-agent-hitl`: LangGraph agent with human-in-the-loop."""

from __future__ import annotations

import json
import re

from lab.lesson_api import (
    ChatRequest,
    FakeReply,
    LessonModule,
    ToolCall,
)
from lab.lessons.langgraph_agent_hitl.dataset import INFO, SOURCE, RetailTask
from lab.lessons.langgraph_agent_hitl.metrics import METRICS
from lab.lessons.langgraph_agent_hitl.narrative import CLAIMS, LESSON_ID, TITLE, build_lesson
from lab.lessons.langgraph_agent_hitl.resources import HitlResources, lifespan, prepare
from lab.lessons.langgraph_agent_hitl.scoring import HitlOutput, score
from lab.lessons.langgraph_agent_hitl.variants import VARIANTS

NOTES = (
    "Single-shot adaptation of τ-bench retail: the user message is the task instruction; there is"
    " no LLM user simulator. Numbers are not comparable to the τ-bench leaderboard. The reviewer"
    " is scripted from each task's expected actions (an upper bound on a real reviewer). Costs are"
    " at OpenCode Go list prices. Sample n=12 by default (Wilson intervals ~±25 pp on rates)."
)


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline preview: drive a short read → write → final reply trajectory."""
    if req.role != "generator":
        return "OK"
    messages = req.messages
    # After a tool result, either propose a write or finish.
    tool_msgs = [m for m in messages if m.role == "tool"]
    if tool_msgs:
        last = tool_msgs[-1]
        if last.content and last.content.startswith("Rejected by reviewer"):
            # Corrected write after rejection.
            return FakeReply(
                tool_calls=(
                    ToolCall(
                        id="call_fix",
                        name="cancel_pending_order",
                        arguments=json.dumps(
                            {"order_id": "#W0000000", "reason": "no longer needed"}
                        ),
                    ),
                )
            )
        if any(m.name in {"get_order_details", "get_user_details"} for m in tool_msgs):
            # After a read, attempt a write (may be wrong — tests cover both).
            return FakeReply(
                tool_calls=(
                    ToolCall(
                        id="call_write",
                        name="cancel_pending_order",
                        arguments=json.dumps(
                            {"order_id": "#W0000000", "reason": "no longer needed"}
                        ),
                    ),
                )
            )
        return "Done. Your request has been processed."
    # First turn: look up the order mentioned in the brief, if any.
    text = messages[-1].content or ""
    order = re.search(r"#W\d+", text)
    order_id = order.group(0) if order else "#W0000000"
    return FakeReply(
        tool_calls=(
            ToolCall(
                id="call_read",
                name="get_order_details",
                arguments=json.dumps({"order_id": order_id}),
            ),
        )
    )


LESSON: LessonModule[RetailTask, HitlOutput, HitlResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator"}),
    dataset=SOURCE,
    default_sample=12,
    sample_seed=606,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    lifespan=lifespan,
    notes=(NOTES,),
    fake_responder=fake_responder,
)

__all__ = ["INFO", "LESSON", "LESSON_ID", "TITLE"]
