"""EXT-8 prepare additions and EXT-24/EXT-1 alias extras and reasoning-off diagnostics."""

from __future__ import annotations

import dataclasses
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from lab.domain.config import AliasConfig, ConfigError
from lab.domain.diagnostics import reasoning_warnings
from lab.domain.types import Price, Usage
from lab.lesson_api import DatasetInfo, FnVariant
from lab.orchestration.context import PrepareContext, RunContext
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.builders import PRICING, call, sample
from tests.toy_lesson import LESSON, Answer, Question, parse_answer


class CorpusFetcher:
    """A locked dataset file with more rows than any selection."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.asked: list[str] = []

    async def file(self, info: DatasetInfo, filename: str) -> Path:
        self.asked.append(filename)
        return self.path


async def test_prepare_reads_the_full_locked_file_and_meters_rerank_as_prepare(
    tmp_path: Path,
) -> None:
    corpus = tmp_path / "corpus.txt"
    corpus.write_text("\n".join(f"doc {i} about multiplication" for i in range(50)))
    seen: dict[str, Any] = {}

    async def prepare(ctx: PrepareContext, selected: Sequence[Question]) -> None:
        path = await ctx.files.file(LESSON.dataset.info, "corpus.txt")
        docs = path.read_text().splitlines()
        assert ctx.reranker is not None
        ranked = await ctx.reranker.rerank("multiplication doc 7", docs, top_n=3)
        seen.update(
            selected=len(selected),
            docs=len(docs),
            top=ranked.items[0].index,
            postgres=ctx.postgres_url,
            now=ctx.clock.now(),
        )

    lesson = dataclasses.replace(LESSON, roles=LESSON.roles | {"reranker"}, prepare=prepare)
    rerank_price = Price(input_per_mtok=0.0)
    pricing = PRICING.model_copy(
        update={"models": PRICING.models | {"BAAI/bge-reranker-base": rerank_price}}
    )
    h = harness.make(tmp_path, pricing=pricing)
    h.deps.fetcher = CorpusFetcher(corpus)
    h.deps.postgres_url = "postgresql://lab@localhost/lab"
    summary = await run_lesson(lesson, RunOptions(sample=3), h.deps)

    assert summary.status == "complete"
    assert seen["selected"] == 3 and seen["docs"] == 50 and seen["top"] == 7
    assert seen["postgres"] is None  # fake mode never hands out the live database
    assert seen["now"] <= h.clock.now()
    assert "prepare" in {e.kind for e in h.ledger.entries()}


async def test_prepare_gets_the_postgres_url_in_live_mode(tmp_path: Path) -> None:
    urls: list[str | None] = []

    async def prepare(ctx: PrepareContext, selected: Sequence[Question]) -> None:
        urls.append(ctx.postgres_url)

    h = harness.make(tmp_path, mode="live")
    h.deps.postgres_url = "postgresql://lab@localhost/lab"
    await run_lesson(dataclasses.replace(LESSON, prepare=prepare), RunOptions(sample=1), h.deps)
    assert urls == ["postgresql://lab@localhost/lab"]


def _with_extra(h: harness.Harness, **extra: Any) -> None:
    alias = h.deps.models.aliases["chat-small"]
    h.deps.models = h.deps.models.model_copy(
        update={
            "aliases": h.deps.models.aliases
            | {"chat-small": AliasConfig(**(alias.model_dump() | {"extra": extra}))}
        }
    )


async def test_alias_extras_reach_every_request_and_the_config_hash(tmp_path: Path) -> None:
    plain = harness.make(tmp_path / "plain")
    base = await run_lesson(LESSON, RunOptions(sample=1), plain.deps)
    h = harness.make(tmp_path / "extra")
    _with_extra(h, top_k=20)
    summary = await run_lesson(LESSON, RunOptions(sample=1), h.deps)
    assert all(r.extra.get("top_k") == 20 for r in h.gateway.requests if r.alias == "chat-small")
    assert {v.config_hash for v in summary.variants}.isdisjoint(
        {v.config_hash for v in base.variants}
    )


async def test_a_request_extra_that_clashes_with_the_alias_stops_the_run(tmp_path: Path) -> None:
    async def clashing(q: Question, ctx: RunContext, _: None) -> Answer:
        result = await ctx.chat("generator", [], extra={"top_k": 5})
        return Answer(raw=result.content or "", value=parse_answer(result.content))

    lesson = dataclasses.replace(
        LESSON, variants=[FnVariant(id="clash", version="1", output_type=Answer, fn=clashing)]
    )
    h = harness.make(tmp_path)
    _with_extra(h, top_k=20)
    with pytest.raises(ConfigError, match="top_k"):
        await run_lesson(lesson, RunOptions(sample=2), h.deps)


def test_report_warns_when_a_reasoning_off_alias_produced_reasoning_tokens() -> None:
    thinking = call()
    thinking = thinking.model_copy(
        update={"usage": Usage(prompt_tokens=600, completion_tokens=80, reasoning_tokens=37)}
    )
    records = [sample("a", calls=[thinking]), sample("b", calls=[call()])]
    [warning] = reasoning_warnings(records, {"chat-small"})
    assert "chat-small" in warning and "18.5 reasoning tokens per call" in warning
    assert reasoning_warnings(records, {"judge"}) == []
    assert reasoning_warnings([sample("c")], {"chat-small"}) == []
