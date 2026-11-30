"""Scenarios 5, 5b and 6: budget guard, spend ledger, transport retries and health."""

from __future__ import annotations

import datetime as dt
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from lab.adapters.fake_gateway import FakeReply
from lab.adapters.spend_ledger import JsonlSpendLedger, MemoryLedger, ReadOnlyLedger
from lab.domain.config import LabConfig
from lab.domain.types import ChatRequest, SpendEntry, Usage
from lab.orchestration.runner import RunOptions, run_lesson
from lab.ports import TransportError
from tests import harness
from tests.toy_lesson import LESSON, fake_responder


def _entry(usd: float) -> SpendEntry:
    return SpendEntry(
        ts=dt.datetime(2026, 11, 29, tzinfo=dt.UTC),
        lesson="rag-hybrid-rerank",
        kind="run",
        mode="live",
        usd=usd,
        prompt_tokens=0,
        completion_tokens=0,
        pricing_version="2026-11-30",
    )


async def test_an_estimate_above_the_per_run_cap_is_refused_before_any_call(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder, lab=LabConfig(max_usd=0.000001))
    summary = await run_lesson(LESSON, RunOptions(), h.deps)
    assert summary.status == "refused" and summary.exit_code == 2
    assert "per-run cap" in (summary.reason or "")
    assert h.gateway.requests == []


async def test_the_total_cap_holds_even_when_the_per_run_cap_is_raised(tmp_path: Path) -> None:
    ledger = MemoryLedger([_entry(4.80), _entry(0.199999)])
    h = harness.make(tmp_path, mode="live", responder=fake_responder, ledger=ledger)
    summary = await run_lesson(LESSON, RunOptions(max_usd=1.00), h.deps)
    assert summary.status == "refused"
    assert "total cap US$ 5.00" in (summary.reason or "")
    assert h.gateway.requests == []


def _priced(prompt_tokens: int) -> Callable[[ChatRequest], FakeReply]:
    def respond(req: ChatRequest) -> FakeReply:
        reply = fake_responder(req)
        assert isinstance(reply, str)
        return FakeReply(
            content=reply, usage=Usage(prompt_tokens=prompt_tokens, completion_tokens=10)
        )

    return respond


_expensive = _priced(400_000)  # US$ 0.048 per call
_costly = _priced(100_000)  # US$ 0.012 per call


async def test_a_run_stops_at_the_cap_keeps_completed_samples_and_resumes(tmp_path: Path) -> None:
    lab = LabConfig(warmup_calls=0, max_usd=0.06, probe_samples=1000, concurrency=1)
    h = harness.make(tmp_path, mode="live", responder=_costly, lab=lab)
    summary = await run_lesson(LESSON, RunOptions(), h.deps)
    assert summary.status == "aborted" and summary.exit_code == 2
    assert "budget hard stop" in (summary.reason or "")
    assert summary.spent_usd <= 0.06 + 1e-9
    done = sum(v.measured for v in summary.variants)
    assert 0 < done < 40
    manifests = [h.store.load(k) for k in h.store.run_keys("toy-lesson")]
    assert {m[0].status for m in manifests if m} == {"aborted"}

    resumed = await run_lesson(LESSON, RunOptions(max_usd=1.0), h.deps)
    assert resumed.status == "complete"
    assert sum(v.measured for v in resumed.variants) == 40 - done


async def test_a_projection_over_the_cap_stops_the_run_early(tmp_path: Path) -> None:
    lab = LabConfig(warmup_calls=0, max_usd=0.50, probe_samples=2, concurrency=1)
    h = harness.make(tmp_path, mode="live", responder=_expensive, lab=lab)
    summary = await run_lesson(LESSON, RunOptions(), h.deps)
    assert summary.status == "aborted"
    assert "projected spend" in (summary.reason or "")
    assert sum(v.measured for v in summary.variants) == 4


async def test_the_token_cap_applies_even_to_free_models(tmp_path: Path) -> None:
    from lab.domain.types import Price, PricingTable

    free = PricingTable(version="free", models={"deepseek-v4.1-flash": Price(input_per_mtok=0.0)})
    lab = LabConfig(warmup_calls=0, max_tokens=1_000_000, probe_samples=1000, concurrency=1)
    h = harness.make(tmp_path, mode="live", responder=_expensive, lab=lab, pricing=free)
    summary = await run_lesson(LESSON, RunOptions(), h.deps)
    assert summary.status == "aborted" and "token cap" in (summary.reason or "")


async def test_every_paid_call_lands_in_the_ledger_including_warmup(tmp_path: Path) -> None:
    ledger = JsonlSpendLedger(tmp_path / "spend.jsonl")
    h = harness.make(tmp_path, mode="live", responder=fake_responder, ledger=ledger)  # type: ignore[arg-type]
    summary = await run_lesson(LESSON, RunOptions(sample=6), h.deps)
    entries = ledger.entries()
    assert {e.kind for e in entries} == {"run", "warmup"}
    assert sum(e.usd for e in entries) == pytest.approx(summary.spent_usd)
    assert len([e for e in entries if e.kind == "run"]) == 12  # one batch per sample
    assert all(json.loads(line) for line in (tmp_path / "spend.jsonl").read_text().splitlines())


async def test_fake_runs_spend_nothing_and_write_nothing(tmp_path: Path) -> None:
    real = JsonlSpendLedger(tmp_path / "spend.jsonl")
    real.append([_entry(1.20)])
    h = harness.make(tmp_path, responder=fake_responder, ledger=ReadOnlyLedger(real))  # type: ignore[arg-type]
    summary = await run_lesson(LESSON, RunOptions(sample=4), h.deps)
    assert summary.status == "complete"
    assert [e.usd for e in real.entries()] == [1.20]
    assert summary.ledger_total_usd == pytest.approx(1.20)


async def test_pruning_the_cache_does_not_change_the_ledger(tmp_path: Path) -> None:
    ledger = JsonlSpendLedger(tmp_path / "spend.jsonl")
    h = harness.make(tmp_path, mode="live", responder=fake_responder, ledger=ledger)  # type: ignore[arg-type]
    await run_lesson(LESSON, RunOptions(sample=3), h.deps)
    before = (tmp_path / "spend.jsonl").read_bytes()
    for key in h.store.run_keys():
        h.store.reset(key)
    assert (tmp_path / "spend.jsonl").read_bytes() == before


class Flaky:
    """Rate-limits the first attempt of every fifth question; one question always times out."""

    def __init__(self) -> None:
        self.seen: set[str] = set()

    def __call__(self, req: ChatRequest) -> FakeReply | str:
        q = req.messages[-1].content or ""
        if req.role != "generator":
            return "OK"
        if q == "What is 4 * 6?":
            return FakeReply(error=TransportError("timeout"))
        key = f"{req.response_format}:{q}"
        a, b = (int(x) for x in q.removeprefix("What is ").removesuffix("?").split(" * "))
        if req.role == "generator" and (a + b) % 5 == 0 and key not in self.seen:
            self.seen.add(key)
            return FakeReply(error=TransportError("429", retry_after_s=1.0))
        return fake_responder(req)


async def test_flaky_calls_are_retried_and_waiting_is_not_latency(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=Flaky())
    summary = await run_lesson(LESSON, RunOptions(sample=40), h.deps)
    assert summary.status == "complete"
    records = [r for k in h.store.run_keys() for r in (h.store.load(k) or (None, []))[1]]
    failed = [r for r in records if r.status == "transport_error"]
    assert {r.sample_id for r in failed} == {"q038"}  # the only 4 * 6
    retried = [r for r in records if r.status == "ok" and r.excluded_ms > 0]
    assert retried, "some samples were retried"
    for r in retried:
        assert r.calls[0].transport_attempts == 2
        assert r.wall_ms == pytest.approx(r.calls[0].latency_ms, abs=0.01)


async def test_a_transport_error_rate_above_five_percent_aborts_the_run(tmp_path: Path) -> None:
    def broken(req: ChatRequest) -> FakeReply | str:
        q = req.messages[-1].content or ""
        if req.role == "generator" and q.endswith(("* 3?", "* 4?")):
            return FakeReply(error=TransportError("503"))
        return fake_responder(req)

    h = harness.make(tmp_path, responder=broken, lab=LabConfig(warmup_calls=0, concurrency=1))
    summary = await run_lesson(LESSON, RunOptions(sample=40), h.deps)
    assert summary.status == "unhealthy" and summary.exit_code == 3
    assert "transport error rate" in (summary.reason or "")


async def test_a_semantic_retry_counts_in_latency_tokens_and_calls(tmp_path: Path) -> None:
    from lab.domain import aggregate as agg
    from lab.domain.aggregate import AggregationContext
    from lab.domain.types import Message
    from lab.lesson_api import FnVariant, RunContext
    from tests.builders import PRICING
    from tests.toy_lesson import Answer, Question, parse_answer

    async def validate_retry(q: Question, ctx: RunContext, _: None) -> Answer:
        messages = [Message(role="user", content=f"What is {q.a} * {q.b}?")]
        first = await ctx.chat("generator", messages)
        if parse_answer(first.content) is not None:
            return Answer(raw=first.content or "", value=parse_answer(first.content))
        retry = await ctx.chat("generator", [*messages, Message(role="user", content="JSON only.")])
        return Answer(raw=retry.content or "", value=parse_answer(retry.content))

    def first_attempt_prose(req: ChatRequest) -> str:
        return "prose" if len(req.messages) == 1 else json.dumps({"answer": 6})

    import dataclasses

    variant = FnVariant(id="validate_retry", version="1", output_type=Answer, fn=validate_retry)
    lesson = dataclasses.replace(LESSON, variants=[variant], claims=())
    h = harness.make(tmp_path, responder=first_attempt_prose)
    await run_lesson(lesson, RunOptions(sample=4), h.deps)
    [key] = h.store.run_keys()
    _, records = h.store.load(key) or (None, [])
    ctx = AggregationContext(pricing=PRICING)
    assert agg.llm_calls_per_request()(records, ctx) == 2
    for r in records:
        assert r.wall_ms == pytest.approx(sum(c.latency_ms for c in r.calls), abs=0.01)
