"""LangChain and LangGraph calls go through the metered gateway like direct calls."""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel

from lab.adapters.langchain_model import to_ai_message, to_gateway_messages
from lab.domain.types import ChatRequest, ChatResult, FakeReply, ToolCall, Usage
from lab.lesson_api import FnVariant, RunContext
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, Answer, Question


class Product(BaseModel):
    answer: int


@tool
def multiply(a: int, b: int) -> int:
    """Multiply two integers."""
    return a * b


def responder(req: ChatRequest) -> FakeReply | str:
    if req.role != "generator":
        return "OK"
    last = req.messages[-1]
    if last.role == "tool":
        return json.dumps({"answer": int(last.content or "0")})
    a, b = (int(x) for x in re.findall(r"\d+", last.content or "")[:2])
    if req.tools:
        args = json.dumps({"a": a, "b": b})
        return FakeReply(tool_calls=(ToolCall(id="c1", name="multiply", arguments=args),))
    return json.dumps({"answer": a * b})


async def structured(q: Question, ctx: RunContext, _: None) -> Answer:
    model = ctx.chat_model("generator").with_structured_output(Product, method="json_schema")
    out = await model.ainvoke(f"What is {q.a} * {q.b}?")
    assert isinstance(out, Product)
    return Answer(raw=out.model_dump_json(), value=out.answer)


class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


async def graph_agent(q: Question, ctx: RunContext, _: None) -> Answer:
    model = ctx.chat_model("generator").bind_tools([multiply])

    async def call_model(state: State) -> dict[str, list[BaseMessage]]:
        return {"messages": [await model.ainvoke(state["messages"])]}

    graph = StateGraph(State)
    graph.add_node("model", call_model)
    graph.add_node("tools", ToolNode([multiply]))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition, ["tools", END])
    graph.add_edge("tools", "model")
    final = await graph.compile().ainvoke(
        {"messages": [HumanMessage(f"What is {q.a} * {q.b}?")]},
        config={"callbacks": [ctx.tools.langchain_callback()]},
    )
    text = str(final["messages"][-1].content)
    return Answer(raw=text, value=json.loads(text)["answer"])


LC_LESSON = dataclasses.replace(
    LESSON,
    variants=[
        FnVariant(id="lc_structured", version="1", output_type=Answer, fn=structured),
        FnVariant(id="lc_graph", version="1", output_type=Answer, fn=graph_agent, expected_calls=2),
    ],
    fake_responder=responder,
)


async def test_structured_output_and_a_langgraph_tool_loop_are_metered(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=responder)
    summary = await run_lesson(LC_LESSON, RunOptions(sample=6), h.deps)
    assert summary.status == "complete", summary.reason
    by_variant: dict[str, Any] = {}
    for key in h.store.run_keys(LC_LESSON.id):
        stored = h.store.load(key)
        assert stored is not None
        by_variant[key.variant_id] = stored[1]
    structured_records = by_variant["lc_structured"]
    assert all(r.status == "ok" and r.scores["correct"] for r in structured_records)
    assert all(len(r.calls) == 1 for r in structured_records)
    graph_records = by_variant["lc_graph"]
    assert all(r.status == "ok" and r.scores["correct"] for r in graph_records), [
        r.error for r in graph_records
    ]
    assert all(len(r.calls) == 2 and r.tool_calls == 1 for r in graph_records)
    sent = [r for r in h.gateway.requests if r.role == "generator" and r.response_format]
    assert sent and sent[0].response_format["json_schema"]["strict"] is True  # type: ignore[index, call-overload]


def test_message_conversion_round_trip() -> None:
    result = ChatResult(
        content=None,
        tool_calls=(
            ToolCall(id="1", name="multiply", arguments='{"a": 2, "b": 3}'),
            ToolCall(id="2", name="multiply", arguments="{broken"),
        ),
        usage=Usage(prompt_tokens=5, completion_tokens=2),
        ttft_ms=1.0,
        latency_ms=2.0,
        upstream_model="deepseek-v4.1-flash",
    )
    ai = to_ai_message(result)
    assert ai.tool_calls[0]["args"] == {"a": 2, "b": 3}
    assert ai.invalid_tool_calls[0]["id"] == "2"  # parse failures stay visible as data
    back = to_gateway_messages([HumanMessage("hi"), ai])
    assert back[1].tool_calls[0].name == "multiply"
