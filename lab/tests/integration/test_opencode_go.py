"""EXT-24: every live call is an OpenCode Go session, a spent allowance stops the run cleanly,
and live runs refuse to start inside a surcharge window."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from lab.adapters.clock import VirtualClock
from lab.adapters.litellm_gateway import LiteLLMGateway
from lab.domain.opencode_go import GoUsage, GoWindow, sample_session
from lab.domain.types import ChatRequest, Message, SurchargeWindow
from lab.orchestration.runner import RunOptions, run_lesson
from lab.ports import GATEWAY_SESSION, ProviderQuotaExhausted, TransportError
from tests import harness
from tests.builders import PRICING
from tests.toy_lesson import LESSON

BASE = "http://gateway.test"
DEEPSEEK_2X = SurchargeWindow(
    days="mon-fri", utc=("01:00-04:00", "06:00-10:00"), factor=2.0, models=("deepseek-v4.1-flash",)
)
MONDAY_7_UTC = dt.datetime(2026, 11, 30, 7, 0, tzinfo=dt.UTC)
MONDAY_14_UTC = dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.UTC)


def _answer(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    numbers = [int(x) for x in re.findall(r"\d+", body["messages"][-1]["content"])[:2]]
    content = json.dumps({"answer": numbers[0] * numbers[1]}) if len(numbers) == 2 else "OK"
    chunks = [
        {"model": "deepseek-v4.1-flash", "choices": [{"index": 0, "delta": {"content": content}}]},
        {
            "model": "deepseek-v4.1-flash",
            "choices": [],
            "usage": {"prompt_tokens": 30, "completion_tokens": 8},
        },
    ]
    sse = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, content=sse.encode(), headers={"content-type": "text/event-stream"})


def _usage(status: str = "ok", percent: float = 10) -> GoUsage:
    return GoUsage(
        windows=(
            GoWindow(
                name="rolling",
                status=status,
                percent=percent,
                resets_at=dt.datetime(2026, 11, 30, 20, 23, tzinfo=dt.UTC),
            ),
        )
    )


class StaticQuota:
    def __init__(self, usage: GoUsage | None) -> None:
        self.usage = usage
        self.calls = 0

    async def __call__(self) -> GoUsage | None:
        self.calls += 1
        return self.usage


def _live_gateway(h: harness.Harness, quota: StaticQuota | None = None) -> LiteLLMGateway:
    return LiteLLMGateway(
        base_url=BASE,
        api_key="sk-test",
        clock=h.clock,
        timeout_s=5,
        upstreams=harness.UPSTREAMS,
        http_client=httpx.AsyncClient(),
        quota=quota,
    )


@respx.mock
async def test_every_gateway_call_carries_the_sample_session_header(tmp_path: Path) -> None:
    route = respx.post(f"{BASE}/v1/chat/completions").mock(side_effect=_answer)
    h = harness.make(tmp_path)
    h.deps.gateway = _live_gateway(h)
    summary = await run_lesson(LESSON, RunOptions(sample=4), h.deps)
    assert summary.status == "complete"
    hashes = {v.variant_id: v.config_hash for v in summary.variants}
    expected = {
        sample_session(LESSON.id, hashes[v], s)
        for v in hashes
        for s in h.store.cached_sample_ids(
            next(k for k in h.store.run_keys(LESSON.id) if k.variant_id == v)
        )
    }
    sessions = [c.request.headers["x-opencode-session"] for c in route.calls]
    assert "lab-toy-lesson-warmup" in sessions
    assert set(sessions) - {"lab-toy-lesson-warmup"} == expected
    assert len(expected) == 8  # 2 variants x 4 samples, one session each


@respx.mock
async def test_embedding_calls_carry_the_current_session() -> None:
    route = respx.post(f"{BASE}/v1/embeddings").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "bge-m3",
                "data": [{"index": 0, "embedding": [0.1]}],
                "usage": {"prompt_tokens": 2},
            },
        )
    )
    gw = LiteLLMGateway(base_url=BASE, api_key="k", clock=VirtualClock(), timeout_s=5)
    token = GATEWAY_SESSION.set("lab-rag-prepare-1")
    try:
        await gw.embed(["a"], alias="embed")
    finally:
        GATEWAY_SESSION.reset(token)
    assert route.calls.last.request.headers["x-opencode-session"] == "lab-rag-prepare-1"


@respx.mock
async def test_quota_exhaustion_stops_the_run_without_retrying_and_keeps_records(
    tmp_path: Path,
) -> None:
    served = 0

    def go(request: httpx.Request) -> httpx.Response:
        nonlocal served
        if served >= 10:
            return httpx.Response(429, json={"error": {"message": "Too Many Requests"}})
        served += 1
        return _answer(request)

    route = respx.post(f"{BASE}/v1/chat/completions").mock(side_effect=go)
    h = harness.make(tmp_path)
    quota = StaticQuota(_usage("rate-limited", 100))
    h.deps.gateway = _live_gateway(h, quota)
    summary = await run_lesson(LESSON, RunOptions(sample=8, concurrency=1), h.deps)

    assert summary.status == "aborted"
    assert summary.reason is not None and "allowance exhausted" in summary.reason
    assert "resets 2026-11-30 20:23 UTC" in summary.reason
    assert route.call_count == 11  # 10 answers (1 warmup + 9 samples) and one 429, no retry
    kept = sum(len(h.store.cached_sample_ids(k)) for k in h.store.run_keys(LESSON.id))
    assert kept == 9

    quota.usage = _usage()
    served = -100  # the allowance is back
    resumed = await run_lesson(LESSON, RunOptions(sample=8, concurrency=1), h.deps)
    assert resumed.status == "complete"
    assert sum(v.measured for v in resumed.variants) == 16 - 9


@respx.mock
async def test_an_ordinary_429_stays_retryable() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(429, json={"error": {"message": "slow down"}})
    )
    gw = LiteLLMGateway(
        base_url=BASE,
        api_key="k",
        clock=VirtualClock(),
        timeout_s=5,
        quota=StaticQuota(_usage()),
    )
    req = ChatRequest(role="generator", alias="chat-small", messages=(Message(role="user"),))
    with pytest.raises(TransportError):
        await gw.complete(req)


@respx.mock
async def test_a_429_whose_body_names_the_allowance_stops_without_reading_usage() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            429, json={"error": {"message": "OpenCode Go usage limit reached"}}
        )
    )
    gw = LiteLLMGateway(base_url=BASE, api_key="k", clock=VirtualClock(), timeout_s=5)
    req = ChatRequest(role="generator", alias="chat-small", messages=(Message(role="user"),))
    with pytest.raises(ProviderQuotaExhausted):
        await gw.complete(req)


def _live(tmp_path: Path, start: dt.datetime, **kw: Any) -> harness.Harness:
    pricing = PRICING.model_copy(update={"surcharge_windows": [DEEPSEEK_2X]})
    return harness.make(tmp_path, mode="live", pricing=pricing, start=start, **kw)


async def test_run_refuses_to_start_inside_a_surcharge_window_without_allow_peak(
    tmp_path: Path,
) -> None:
    h = _live(tmp_path, MONDAY_7_UTC)
    summary = await run_lesson(LESSON, RunOptions(sample=2), h.deps)
    assert summary.status == "refused" and summary.exit_code == 2
    assert summary.reason is not None and "--allow-peak" in summary.reason
    assert not h.gateway.requests


async def test_allow_peak_runs_and_marks_the_manifest(tmp_path: Path) -> None:
    h = _live(tmp_path, MONDAY_7_UTC)
    summary = await run_lesson(LESSON, RunOptions(sample=2, allow_peak=True), h.deps)
    assert summary.status == "complete"
    stored = h.store.load(h.store.run_keys(LESSON.id)[0])
    assert stored is not None and stored[0].surcharge_window is not None


async def test_afternoon_run_starts_and_fake_runs_ignore_the_window(tmp_path: Path) -> None:
    assert await run_lesson(LESSON, RunOptions(sample=2), _live(tmp_path, MONDAY_14_UTC).deps)
    fake = harness.make(tmp_path / "fake", start=MONDAY_7_UTC)
    fake.deps.pricing = PRICING.model_copy(update={"surcharge_windows": [DEEPSEEK_2X]})
    assert (await run_lesson(LESSON, RunOptions(sample=2), fake.deps)).status == "complete"


async def test_estimate_warns_when_a_run_would_cross_a_window(tmp_path: Path) -> None:
    h = _live(tmp_path, dt.datetime(2026, 11, 30, 5, 59, 55, tzinfo=dt.UTC))
    summary = await run_lesson(LESSON, RunOptions(sample=20, dry_run=True), h.deps)
    assert any("crosses the surcharge window" in w for w in summary.warnings)


async def test_live_run_refuses_when_the_go_allowance_is_exhausted(tmp_path: Path) -> None:
    h = _live(tmp_path, MONDAY_14_UTC)
    h.deps.quota = StaticQuota(_usage("rate-limited", 100))
    summary = await run_lesson(LESSON, RunOptions(sample=2), h.deps)
    assert summary.status == "refused"
    assert summary.reason is not None and "allowance is exhausted" in summary.reason
    assert not h.gateway.requests
