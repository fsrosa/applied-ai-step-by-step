"""EXT-7: run-long lesson resources."""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

from lab.domain.config import LabConfig
from lab.domain.types import ChatRequest, FakeReply, Usage
from lab.lesson_api import FnVariant, LessonModule
from lab.orchestration.context import PrepareContext, RunContext
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, Answer, Question, fake_responder, parse_answer


class Pool:
    def __init__(self) -> None:
        self.opened = 0
        self.closed = 0
        self.seen: list[str] = []


def _lesson(pool: Pool, fn: Any = None) -> Any:
    async def prepare(pctx: PrepareContext, samples: Sequence[Question]) -> str:
        return "prepared"

    @asynccontextmanager
    async def lifespan(pctx: PrepareContext, prepared: str) -> AsyncIterator[Any]:
        assert prepared == "prepared"
        pool.opened += 1
        try:
            yield pool
        finally:
            pool.closed += 1

    async def use(q: Question, ctx: RunContext, resources: Pool) -> Answer:
        resources.seen.append(q.id)
        result = await ctx.chat("generator", [*_ask(q)])
        return Answer(raw=result.content or "", value=parse_answer(result.content))

    base = cast("LessonModule[Question, Answer, Any]", LESSON)
    return dataclasses.replace(
        base,
        prepare=prepare,
        lifespan=lifespan,
        variants=[FnVariant(id="v", version="1", output_type=Answer, fn=fn or use)],
    )


def _ask(q: Question) -> Any:
    from lab.domain.types import Message

    return [Message(role="user", content=f"What is {q.a} * {q.b}?")]


async def test_variants_receive_the_yielded_resources(tmp_path: Path) -> None:
    pool = Pool()
    summary = await run_lesson(_lesson(pool), RunOptions(sample=3), harness.make(tmp_path).deps)
    assert summary.status == "complete"
    assert (pool.opened, pool.closed) == (1, 1)
    assert len(pool.seen) == 3


async def test_lifespan_is_closed_after_a_crash(tmp_path: Path) -> None:
    pool = Pool()

    async def crash(q: Question, ctx: RunContext, resources: Pool) -> Answer:
        raise RuntimeError("boom")

    summary = await run_lesson(
        _lesson(pool, crash), RunOptions(sample=2), harness.make(tmp_path).deps
    )
    assert summary.variants[0].crashes == 2
    assert (pool.opened, pool.closed) == (1, 1)


async def test_lifespan_is_closed_after_a_budget_abort(tmp_path: Path) -> None:
    def costly(req: ChatRequest) -> FakeReply:
        reply = fake_responder(req)
        assert isinstance(reply, str)
        return FakeReply(content=reply, usage=Usage(prompt_tokens=100_000, completion_tokens=10))

    pool = Pool()
    lab = LabConfig(warmup_calls=0, max_usd=0.03, probe_samples=1000, concurrency=1)
    h = harness.make(tmp_path, mode="live", responder=costly, lab=lab)
    summary = await run_lesson(_lesson(pool), RunOptions(sample=10), h.deps)
    assert summary.status == "aborted" and "budget hard stop" in (summary.reason or "")
    assert (pool.opened, pool.closed) == (1, 1)
