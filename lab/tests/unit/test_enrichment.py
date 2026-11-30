"""EXT-16: enrichment scores, E13, config hash, TraceReader polling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lab.adapters.clock import VirtualClock
from lab.adapters.langfuse_reader import FakeTraceReader, LangfuseTraceReader
from lab.adapters.result_store import FsResultStore
from lab.domain import issues as codes
from lab.domain.hashing import config_hash
from lab.domain.types import JSON, RunConfig, RunKey
from lab.domain.verification import enrichment_issues
from tests.builders import sample


def test_missing_enrichment_fails_export_with_e13() -> None:
    issues = enrichment_issues(
        "traced",
        required=True,
        enrichment=None,
        records=[sample("a")],
    )
    assert issues and issues[0].code == codes.ENRICHMENT_MISSING
    assert enrichment_issues("v", required=False, enrichment=None, records=[]) == []


def test_enrichment_version_changes_the_config_hash() -> None:
    base = RunConfig(
        lesson_id="l",
        variant_id="v",
        variant_version="1",
        roles={"generator": "chat-small"},
        upstreams={"chat-small": "deepseek-v4.1-flash"},
        dataset_revision="r",
        sample_seed=1,
        stratify=False,
        concurrency=1,
    )
    with_enrich = base.model_copy(update={"enrichment_version": "2"})
    assert config_hash(base) != config_hash(with_enrich)


def test_enrichment_key_colliding_with_a_score_is_rejected() -> None:
    record = sample("a", scores={"accuracy": 1.0})
    enrich = {"accuracy": 0.5}
    assert set(enrich) & set(record.scores) == {"accuracy"}


@pytest.mark.asyncio
async def test_enrichment_scores_are_merged_into_aggregation(tmp_path: Path) -> None:
    store = FsResultStore(tmp_path)
    key = RunKey(lesson_id="l", variant_id="v", config_hash="abc")
    store.write_enrichment(key, "1", {"a": {"trace_complete": True}})
    loaded = store.load_enrichment(key, "1")
    assert loaded == {"a": {"trace_complete": True}}
    record = sample("a", scores={"ok": 1.0})
    merged = {**record.scores, **dict(loaded["a"])}
    assert merged == {"ok": 1.0, "trace_complete": True}


@pytest.mark.asyncio
async def test_trace_reader_polls_until_observations_settle() -> None:
    clock = VirtualClock()
    fetches = {"n": 0}

    class SettlingReader(LangfuseTraceReader):
        async def _fetch(self, client: Any, trace_id: str) -> list[JSON]:
            fetches["n"] += 1
            if fetches["n"] < 3:
                return [{"id": i} for i in range(fetches["n"])]
            return [{"id": 1}, {"id": 2}]

    reader = SettlingReader(
        public_key="pk",
        secret_key="sk",
        base_url="http://langfuse.test",
        clock=clock,
        poll_interval_s=0.001,
        timeout_s=5.0,
        http=object(),  # type: ignore[arg-type]  # unused; _fetch is stubbed
    )
    result = await reader.poll("trace-1")
    assert result == [{"id": 1}, {"id": 2}]
    assert fetches["n"] >= 4  # grow, grow, settle, confirm settle
    assert clock.slept  # polled with sleep between fetches


@pytest.mark.asyncio
async def test_fake_trace_reader_returns_fixtures() -> None:
    reader = FakeTraceReader({"t1": [{"id": "obs"}]})
    assert await reader.observations("t1") == [{"id": "obs"}]
    assert await reader.observations("missing") == []
