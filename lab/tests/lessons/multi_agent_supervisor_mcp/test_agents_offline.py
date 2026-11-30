"""Offline agent loops with a scripted FakeGateway responder."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from lesson_contract import Lesson
from lesson_contract.authoring import entity, scene, step

from lab.domain.types import ChatRequest, FakeReply, ToolCall
from lab.lesson_api import FnVariant, InlineDataset, LessonModule
from lab.lessons.multi_agent_supervisor_mcp.agents import (
    TracePad,
    run_routed,
    run_single,
    run_supervisor,
)
from lab.lessons.multi_agent_supervisor_mcp.dataset import INFO
from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS, TravelGoal
from lab.lessons.multi_agent_supervisor_mcp.lc_tools import inprocess_tools
from lab.lessons.multi_agent_supervisor_mcp.metrics import METRICS
from lab.lessons.multi_agent_supervisor_mcp.resources import TravelResources
from lab.lessons.multi_agent_supervisor_mcp.scoring import TravelOutput, collect_evidence, score
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.lessons.multi_agent_supervisor_mcp.fixtures import db, goal, tools


def travel_responder(req: ChatRequest) -> FakeReply | str:
    if req.role != "generator":
        return "OK"
    if req.response_format:
        # Only the user turn — system triage prompt names every domain.
        text = next(
            (m.content or "" for m in reversed(req.messages) if m.role == "user"),
            "",
        ).lower()
        domains = [d for d in DOMAINS if d in text] or ["attraction"]
        return json.dumps({"domains": domains})
    prior = {tc.name for m in req.messages if m.role == "assistant" for tc in (m.tool_calls or ())}
    tool_names = {t.name for t in (req.tools or ())}
    last = req.messages[-1]
    done_tools = {"book_hotel", "book_restaurant", "book_train", "get_attraction"}
    if last.role == "tool" and prior & done_tools:
        blob = " ".join(m.content or "" for m in req.messages if m.role == "tool")
        refs = re.findall(r"Reference: ([A-F0-9]{8})", blob)
        phones = re.findall(r'"phone": "([^"]+)"', blob)
        fees = re.findall(r'"entrance fee": "([^"]+)"', blob)
        names = re.findall(r'"name": "([^"]+)"', blob)
        trains = re.findall(r'"trainID": "([^"]+)"', blob)
        parts: list[str] = []
        if names:
            parts.append(f"I recommend {names[-1]}.")
        if phones:
            parts.append(f"Phone {phones[-1]}.")
        if fees:
            parts.append(f"Entrance fee {fees[-1]}.")
        if trains:
            parts.append(f"Train {trains[-1]}.")
        parts.extend(f"Reference: {r}." for r in refs)
        if parts:
            return " ".join(parts)
    if last.role == "tool":
        handoffs = sorted(n for n in tool_names if n.startswith("ask_") and n.endswith("_worker"))
        pending = [n for n in handoffs if n not in prior]
        if pending:
            user = next((m.content or "" for m in req.messages if m.role == "user"), "").lower()
            for name in pending:
                domain = name.removeprefix("ask_").removesuffix("_worker")
                if domain in user or len(pending) == 1:
                    return FakeReply(
                        tool_calls=(
                            ToolCall(
                                id="h",
                                name=name,
                                arguments=json.dumps({"request": user[:240]}),
                            ),
                        )
                    )
        # Worker / agent mid-loop: fall through to issue the next domain tool.
    if not req.tools:
        return "Done."
    tool_names = {t.name for t in req.tools}
    user = next((m.content or "" for m in req.messages if m.role == "user"), "").lower()
    prior = {tc.name for m in req.messages if m.role == "assistant" for tc in (m.tool_calls or ())}
    handoffs = sorted(n for n in tool_names if n.startswith("ask_") and n.endswith("_worker"))
    if handoffs:
        needed = [
            n for n in handoffs if n.removeprefix("ask_").removesuffix("_worker") in user
        ] or handoffs[:1]
        for name in needed:
            if name not in prior:
                return FakeReply(
                    tool_calls=(
                        ToolCall(
                            id="h1",
                            name=name,
                            arguments=json.dumps({"request": user[:240]}),
                        ),
                    )
                )
        return "Combined reply with the worker reports above."

    def call(name: str, args: dict[str, Any]) -> FakeReply:
        return FakeReply(tool_calls=(ToolCall(id="c1", name=name, arguments=json.dumps(args)),))

    if "book_hotel" in tool_names and "find_hotels" in prior and "book_hotel" not in prior:
        return call(
            "book_hotel",
            {"name": "allenbell", "people": 1, "day": "wednesday", "stay": 5},
        )
    if (
        "get_attraction" in tool_names
        and "find_attractions" in prior
        and "get_attraction" not in prior
    ):
        find_out = next(
            (
                m.content
                for m in req.messages
                if m.role == "tool" and m.content and "matches" in m.content
            ),
            '{"results":[{"name":"riverboat georgina"}]}',
        )
        name = json.loads(find_out)["results"][0]["name"]
        return call("get_attraction", {"name": name})
    if (
        "book_restaurant" in tool_names
        and "find_restaurants" in prior
        and "book_restaurant" not in prior
    ):
        return call(
            "book_restaurant",
            {"name": "hakka", "people": 1, "day": "tuesday", "time": "16:45"},
        )
    if "book_train" in tool_names and "find_trains" in prior and "book_train" not in prior:
        find_out = next(
            (
                m.content
                for m in req.messages
                if m.role == "tool" and m.content and "trainID" in m.content
            ),
            '{"results":[{"trainID":"TR8192"}]}',
        )
        tid = json.loads(find_out)["results"][0]["trainID"]
        return call("book_train", {"train_id": tid, "people": 1})
    if "find_hotels" in tool_names and (
        "hotel" in user or "place to stay" in user or "stay" in user
    ):
        return call(
            "find_hotels",
            {"area": "east", "stars": "4", "parking": "yes", "internet": "yes"},
        )
    if "find_attractions" in tool_names and (
        "attraction" in user or "boat" in user or "places to go" in user
    ):
        return call("find_attractions", {"area": "north", "type": "boat"})
    if "find_restaurants" in tool_names and "restaurant" in user:
        return call(
            "find_restaurants",
            {"area": "north", "food": "chinese", "pricerange": "expensive"},
        )
    if "find_trains" in tool_names and "train" in user:
        return call(
            "find_trains",
            {
                "departure": "bishops stortford",
                "destination": "cambridge",
                "day": "tuesday",
                "arrive_by": "12:45",
            },
        )
    name = sorted(tool_names)[0]
    return call(name, {})


def _stub_build(variant: str):
    def build(results):  # type: ignore[no-untyped-def]
        return Lesson.model_validate(
            {
                "schema_version": 1,
                "id": f"mas-offline-{variant}",
                "title": "offline",
                "summary": "offline",
                "level": "advanced",
                "minutes": 1,
                "layout": {"cols": 1, "rows": 1},
                "metrics": results.metrics,
                "goals": [],
                "steps": [
                    step(
                        "x",
                        short="x",
                        chapter="problem",
                        title="x",
                        body="x",
                        scene=scene(entities=[entity("a", "service", "A", 0, 0)]),
                        metrics=results.variants[variant].metrics,
                    )
                ],
                "provenance": results.provenance,
            }
        )

    return build


async def _ready(resources: TravelResources) -> TravelResources:
    return resources


def _resources(tmp_path: Path) -> TravelResources:
    path = tmp_path / "db.json"
    path.write_text("{}")
    travel = tools()
    return TravelResources(
        db=db(),
        travel=travel,
        db_path=path,
        inprocess={d: inprocess_tools(travel, [d]) for d in DOMAINS},
        mcp={d: inprocess_tools(travel, [d]) for d in DOMAINS},
    )


@pytest.mark.asyncio
async def test_single_agent_finds_and_books_offline(tmp_path: Path) -> None:
    g = goal("SNG01884")
    resources = _resources(tmp_path)

    async def run(sample: TravelGoal, ctx: Any, res: TravelResources) -> TravelOutput:
        pad = TracePad()
        tool_list = inprocess_tools(res.travel, DOMAINS, agent="agent", on_event=pad.on_tool)
        reply = await run_single(sample.request, ctx.chat_model("generator"), tool_list, ctx, pad)
        evidence = collect_evidence(res.db, reply, pad.events)
        return TravelOutput(
            reply=reply,
            trace=pad.events,
            handoffs=pad.handoffs,
            budget_hit=pad.budget_hit,
            **evidence,
        )

    lesson = LessonModule(
        id="mas-offline-single",
        roles=frozenset({"generator"}),
        dataset=InlineDataset(info=INFO, samples=(g,)),
        default_sample=1,
        sample_seed=1,
        stratify=False,
        variants=[FnVariant(id="single_inproc", version="1", output_type=TravelOutput, fn=run)],
        score=score,
        metrics=METRICS,
        build_lesson=_stub_build("single_inproc"),
        prepare=lambda pctx, samples: _ready(resources),
        fake_responder=travel_responder,
    )
    h = harness.make(tmp_path, responder=travel_responder)
    summary = await run_lesson(lesson, RunOptions(sample=1), h.deps)
    assert summary.status == "complete", summary.reason
    record = h.store.load(h.store.run_keys(lesson.id)[0])[1][0]  # type: ignore[index]
    assert record.status == "ok"
    assert record.scores["handoffs"] == 0
    assert record.scores["tool_calls"] >= 1


@pytest.mark.asyncio
async def test_supervisor_issues_handoffs(tmp_path: Path) -> None:
    g = goal("MUL1598")
    resources = _resources(tmp_path)

    async def run(sample: TravelGoal, ctx: Any, res: TravelResources) -> TravelOutput:
        pad = TracePad()
        by_domain = {
            d: inprocess_tools(res.travel, [d], agent=f"{d}_worker", on_event=pad.on_tool)
            for d in DOMAINS
        }
        reply = await run_supervisor(
            sample.request, ctx.chat_model("generator"), by_domain, ctx, pad
        )
        evidence = collect_evidence(res.db, reply, pad.events)
        return TravelOutput(
            reply=reply,
            trace=pad.events,
            handoffs=pad.handoffs,
            budget_hit=pad.budget_hit,
            **evidence,
        )

    lesson = LessonModule(
        id="mas-offline-sup",
        roles=frozenset({"generator"}),
        dataset=InlineDataset(info=INFO, samples=(g,)),
        default_sample=1,
        sample_seed=1,
        stratify=False,
        variants=[FnVariant(id="supervisor", version="1", output_type=TravelOutput, fn=run)],
        score=score,
        metrics=METRICS,
        build_lesson=_stub_build("supervisor"),
        prepare=lambda pctx, samples: _ready(resources),
        fake_responder=travel_responder,
    )
    h = harness.make(tmp_path, responder=travel_responder)
    summary = await run_lesson(lesson, RunOptions(sample=1), h.deps)
    assert summary.status == "complete", summary.reason
    record = h.store.load(h.store.run_keys(lesson.id)[0])[1][0]  # type: ignore[index]
    assert record.scores["handoffs"] >= 1


@pytest.mark.asyncio
async def test_triage_one_domain_skips_supervisor(tmp_path: Path) -> None:
    g = goal("SNG1066")
    resources = _resources(tmp_path)

    async def run(sample: TravelGoal, ctx: Any, res: TravelResources) -> TravelOutput:
        pad = TracePad()
        by_domain = {
            d: inprocess_tools(res.travel, [d], agent=f"{d}_worker", on_event=pad.on_tool)
            for d in DOMAINS
        }
        reply, triage, failed = await run_routed(
            sample.request, ctx.chat_model("generator"), by_domain, ctx, pad
        )
        evidence = collect_evidence(res.db, reply, pad.events)
        return TravelOutput(
            reply=reply,
            trace=pad.events,
            handoffs=pad.handoffs,
            budget_hit=pad.budget_hit,
            triage=triage,
            triage_failed=failed,
            **evidence,
        )

    lesson = LessonModule(
        id="mas-offline-route",
        roles=frozenset({"generator"}),
        dataset=InlineDataset(info=INFO, samples=(g,)),
        default_sample=1,
        sample_seed=1,
        stratify=False,
        variants=[FnVariant(id="routed", version="1", output_type=TravelOutput, fn=run)],
        score=score,
        metrics=METRICS,
        build_lesson=_stub_build("routed"),
        prepare=lambda pctx, samples: _ready(resources),
        fake_responder=travel_responder,
    )
    h = harness.make(tmp_path, responder=travel_responder)
    summary = await run_lesson(lesson, RunOptions(sample=1), h.deps)
    assert summary.status == "complete", summary.reason
    record = h.store.load(h.store.run_keys(lesson.id)[0])[1][0]  # type: ignore[index]
    assert record.output["triage"] == ["attraction"]
    assert all(h["source"] == "router" for h in record.output["handoffs"])
