"""Builders for realistic records used across the test suite."""

from __future__ import annotations

import datetime as dt
from typing import Any

from lab.domain.types import (
    CallRecord,
    Mode,
    Price,
    PricingTable,
    RunConfig,
    RunManifest,
    RunStatus,
    SampleRecord,
    Usage,
)

PRICING = PricingTable(
    version="2026-11-30",
    models={
        "deepseek-v4.1-flash": Price(
            input_per_mtok=0.12,
            cached_input_per_mtok=0.0024,
            output_per_mtok=0.48,
            list_input_per_mtok=0.30,
            list_cached_input_per_mtok=0.006,
            list_output_per_mtok=1.20,
        ),
        "gpt-6-luna": Price(input_per_mtok=0.10, cached_input_per_mtok=0.01, output_per_mtok=0.50),
        "bge-m3": Price(input_per_mtok=0.01),
    },
)


def call(
    *,
    role: str = "generator",
    prompt: int = 600,
    completion: int = 40,
    latency_ms: float = 900.0,
    ttft_ms: float | None = 300.0,
    offset_ms: float = 0.0,
    model: str = "deepseek-v4.1-flash",
    alias: str = "chat-small",
    kind: str = "chat",
    cached: int = 0,
    cache_hit: bool = False,
) -> CallRecord:
    return CallRecord.model_validate(
        {
            "kind": kind,
            "role": role,
            "alias": alias,
            "upstream_model": model,
            "usage": Usage(
                prompt_tokens=prompt, completion_tokens=completion, cached_prompt_tokens=cached
            ),
            "ttft_ms": ttft_ms,
            "latency_ms": latency_ms,
            "offset_ms": offset_ms,
            "cache_hit": cache_hit,
        }
    )


def sample(
    sample_id: str,
    *,
    status: str = "ok",
    wall_ms: float = 1000.0,
    scores: dict[str, Any] | None = None,
    calls: list[CallRecord] | None = None,
    stratum: str = "",
    tool_calls: int = 0,
    error: str | None = None,
) -> SampleRecord:
    return SampleRecord.model_validate(
        {
            "sample_id": sample_id,
            "stratum": stratum,
            "status": status,
            "scores": scores or {},
            "calls": calls if calls is not None else [call()],
            "wall_ms": wall_ms,
            "tool_calls": tool_calls,
            "error": error,
        }
    )


def config(**overrides: Any) -> RunConfig:
    base: dict[str, Any] = {
        "lesson_id": "toy-lesson",
        "variant_id": "baseline",
        "variant_version": "1",
        "variant_params": {},
        "roles": {"generator": "chat-small"},
        "upstreams": {"chat-small": "deepseek-v4.1-flash"},
        "dataset_revision": "abc123",
        "sample_seed": 7,
        "stratify": False,
        "today": dt.date(2026, 11, 30),
        "concurrency": 4,
    }
    return RunConfig.model_validate(base | overrides)


def manifest(
    *,
    mode: Mode = "live",
    dirty: bool = False,
    status: RunStatus = "complete",
    commit: str = "a" * 40,
    finished: dt.datetime | None = dt.datetime(2026, 11, 29, 12, 0, tzinfo=dt.UTC),
    sample_ids: list[str] | None = None,
    digest: str = "d1",
    **config_overrides: Any,
) -> RunManifest:
    return RunManifest(
        config=config(**config_overrides),
        config_hash="0123456789abcdef",
        mode=mode,
        lab_commit=commit,
        dirty=dirty,
        started_at=dt.datetime(2026, 11, 29, 11, 0, tzinfo=dt.UTC),
        finished_at=finished,
        status=status,
        pricing_version="2026-11-30",
        variant_source_digest=digest,
        sample_ids=sample_ids or [],
    )
