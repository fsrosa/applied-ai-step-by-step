"""EXT-11 stage timings and span scoping; EXT-12 unmeasured judge blocks."""

from __future__ import annotations

import dataclasses
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool

from lab.domain.config import AliasConfig, ConfigError
from lab.domain.types import JSON, ChatRequest, ChatResult, Message
from lab.lesson_api import FnVariant
from lab.orchestration.context import RunContext
from lab.orchestration.runner import RunOptions, run_lesson
from lab.ports import CALL_SCOPE, ChatGateway
from tests import harness
from tests.toy_lesson import LESSON, Answer, Question

type Fn = Callable[[Question, RunContext, None], Awaitable[Answer]]


class RecordingSpan:
    def __init__(self, path: str, log: list[str]) -> None:
        self.path = path
        self.log = log
        self.trace_id: str | None = "t" * 32

    @contextmanager
    def span(self, name: str, metadata: Mapping[str, JSON] | None = None) -> Iterator[Any]:
        child = RecordingSpan(f"{self.path}/{name}", self.log)
        self.log.append(child.path)
        yield child

    def traceparent(self) -> str:
        return self.path

    def update(self, **kwargs: Any) -> None:
        return None

    def score(self, name: str, value: float | bool) -> None:
        return None

    def generation(self, **kwargs: Any) -> None:
        self.log.append(f"{self.path}:generation")


class RecordingTracer:
    def __init__(self) -> None:
        self.log: list[str] = []

    @contextmanager
    def sample_span(self, **kwargs: Any) -> Iterator[Any]:
        yield RecordingSpan("root", self.log)

    def flush(self) -> None:
        return None


class ScopeSpy:
    """Records the `traceparent` each gateway call was made under."""

    def __init__(self, inner: ChatGateway) -> None:
        self.inner = inner
        self.seen: list[tuple[str, str | None]] = []

    async def complete(self, req: ChatRequest) -> ChatResult:
        scope = CALL_SCOPE.get()
        self.seen.append((req.role, scope.traceparent if scope else None))
        return await self.inner.complete(req)


def _lesson(fn: Fn, roles: frozenset[str] = frozenset({"generator"})) -> Any:
    return dataclasses.replace(
        LESSON,
        roles=LESSON.roles | roles,
        variants=[FnVariant(id="v", version="1", output_type=Answer, fn=fn)],
    )


def _ask(content: str = "What is 2 * 3?") -> list[Message]:
    return [Message(role="user", content=content)]


async def test_stage_records_elapsed_time_excluding_rate_limit_waits(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    alias = h.deps.models.aliases["chat-small"]
    h.deps.models = h.deps.models.model_copy(
        update={
            "aliases": h.deps.models.aliases
            | {"chat-small": AliasConfig(**(alias.model_dump() | {"rpm": 60}))}
        }
    )

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        async with ctx.stage("retrieval"):
            await h.clock.sleep(0.25)
            await ctx.chat("generator", _ask())
            await ctx.chat("generator", _ask())  # waits ~1 s for the next rpm slot
        await h.clock.sleep(0.1)
        return Answer(raw="", value=None)

    await run_lesson(_lesson(fn), RunOptions(sample=1), h.deps)
    [record] = h.store.load(h.store.run_keys(LESSON.id)[0])[1]  # type: ignore[index]
    [retrieval] = record.stages["retrieval"]
    assert record.excluded_ms >= 500
    assert retrieval == pytest.approx(record.wall_ms - 100, abs=0.01)


async def test_gateway_calls_inside_a_stage_carry_the_stage_traceparent(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    tracer = RecordingTracer()
    spy = ScopeSpy(h.gateway)
    h.deps.tracer, h.deps.gateway = tracer, spy

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        await ctx.chat("generator", _ask())
        async with ctx.stage("retrieve"):
            async with ctx.stage("rerank"):
                await ctx.chat("generator", _ask())
            await ctx.chat("generator", _ask())
        await ctx.chat("generator", _ask())
        return Answer(raw="", value=None)

    await run_lesson(_lesson(fn), RunOptions(sample=1), h.deps)
    measured = [tp for role, tp in spy.seen if role == "generator"]
    assert measured == ["root", "root/retrieve/rerank", "root/retrieve", "root"]


async def test_lab_generations_attach_to_the_open_stage(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    h.deps.lab = h.deps.lab.model_copy(
        update={"tracing": h.deps.lab.tracing.model_copy(update={"generations": "lab"})}
    )
    tracer = RecordingTracer()
    h.deps.tracer = tracer

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        async with ctx.stage("draft"):
            await ctx.chat("generator", _ask())
        return Answer(raw="", value=None)

    await run_lesson(_lesson(fn), RunOptions(sample=1), h.deps)
    assert tracer.log == ["root/draft", "root/draft:generation"]


async def test_langchain_tool_runs_are_recorded_as_tool_stages(tmp_path: Path) -> None:
    h = harness.make(tmp_path)

    @tool
    async def lookup(key: str) -> str:
        """Look a key up."""
        await h.clock.sleep(0.05)
        return key

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        cb = RunnableConfig(callbacks=[ctx.tools.langchain_callback()])

        @tool
        async def handoff(task: str) -> str:
            """Hand a task to a worker."""
            await h.clock.sleep(0.2)
            await lookup.ainvoke({"key": task}, config=cb)
            return "done"

        worker: BaseTool = handoff
        worker.metadata = {"lab_stage": "handoff"}
        await lookup.ainvoke({"key": "a"}, config=cb)
        await worker.ainvoke({"task": "b"}, config=cb)
        async with ctx.tools.timed("local"):
            await h.clock.sleep(0.01)
        return Answer(raw="", value=None)

    await run_lesson(_lesson(fn), RunOptions(sample=1), h.deps)
    [record] = h.store.load(h.store.run_keys(LESSON.id)[0])[1]  # type: ignore[index]
    assert record.tool_calls == 4
    assert record.stages["tool"] == pytest.approx([50, 50, 10])
    assert record.stages["handoff"] == pytest.approx([250])


async def test_judge_time_inside_unmeasured_is_excluded_from_wall_ms(tmp_path: Path) -> None:
    h = harness.make(tmp_path)

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        await h.clock.sleep(0.3)
        async with ctx.unmeasured():
            await ctx.chat("judge", _ask("Grade 6."))
            await h.clock.sleep(2.0)
        return Answer(raw="", value=None)

    await run_lesson(_lesson(fn, frozenset({"generator", "judge"})), RunOptions(sample=1), h.deps)
    [record] = h.store.load(h.store.run_keys(LESSON.id)[0])[1]  # type: ignore[index]
    assert record.wall_ms == pytest.approx(300, abs=0.01)
    assert record.excluded_ms >= 2000
    judged = [e for e in h.ledger.entries() if e.kind == "judge"]
    assert judged and judged[0].prompt_tokens > 0


@pytest.mark.parametrize("where", ["inside", "after"])
async def test_generator_call_inside_or_after_unmeasured_is_rejected(
    tmp_path: Path, where: str
) -> None:
    h = harness.make(tmp_path)

    async def fn(q: Question, ctx: RunContext, _: None) -> Answer:
        async with ctx.unmeasured():
            if where == "inside":
                await ctx.chat("generator", _ask())
        await ctx.chat("generator", _ask())
        return Answer(raw="", value=None)

    with pytest.raises(ConfigError, match=f"'generator' call {where} ctx.unmeasured"):
        await run_lesson(_lesson(fn), RunOptions(sample=1), h.deps)
