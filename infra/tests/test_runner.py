from __future__ import annotations

import pytest
from tools.derivers import CheckResult, CheckSpec, Status
from tools.runner import poll, run


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class FakeProbes:
    def __init__(self, outcomes: dict[str, tuple[Status, str] | Exception]) -> None:
        self.outcomes = outcomes
        self.called: list[str] = []

    def run_check(self, check_id: str) -> tuple[Status, str]:
        self.called.append(check_id)
        outcome = self.outcomes[check_id]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_dependents_of_a_failed_check_are_skipped_not_failed() -> None:
    plan = [
        CheckSpec("langfuse.auth"),
        CheckSpec("langfuse.ingest_roundtrip", needs=("langfuse.auth",)),
        CheckSpec("llm.trace_in_langfuse", needs=("langfuse.auth",)),
        CheckSpec("labdb.tcp"),
    ]
    probes = FakeProbes({"langfuse.auth": ("fail", "401"), "labdb.tcp": ("pass", "ok")})
    results = run(plan, probes, FakeClock())
    assert [(r.id, r.status) for r in results] == [
        ("langfuse.auth", "fail"),
        ("langfuse.ingest_roundtrip", "skip"),
        ("llm.trace_in_langfuse", "skip"),
        ("labdb.tcp", "pass"),
    ]
    assert results[1].detail == "dependency langfuse.auth failed"
    assert probes.called == ["langfuse.auth", "labdb.tcp"]


def test_dependents_of_a_skipped_check_are_skipped_too() -> None:
    plan = [
        CheckSpec("llm.chat", skip_reason="OPENCODE_API_KEY not set"),
        CheckSpec("llm.cache_opt_in", needs=("llm.chat",)),
    ]
    results = run(plan, FakeProbes({}), FakeClock())
    assert [r.detail for r in results] == ["OPENCODE_API_KEY not set", "dependency llm.chat skipped"]


def test_planned_skips_never_reach_the_probes() -> None:
    probes = FakeProbes({})
    run([CheckSpec("llm.chat", skip_reason="OPENCODE_API_KEY not set")], probes, FakeClock())
    assert probes.called == []


def test_an_exception_in_one_check_becomes_a_failure_and_the_run_continues() -> None:
    plan = [CheckSpec("a"), CheckSpec("b")]
    results = run(plan, FakeProbes({"a": ConnectionRefusedError("refused"), "b": ("pass", "")}), FakeClock())
    assert results[0].status == "fail"
    assert "ConnectionRefusedError" in results[0].detail
    assert results[1].status == "pass"


def test_each_result_is_reported_as_it_completes() -> None:
    seen: list[CheckResult] = []
    run([CheckSpec("a"), CheckSpec("b")], FakeProbes({"a": ("pass", ""), "b": ("pass", "")}), FakeClock(), seen.append)
    assert [r.id for r in seen] == ["a", "b"]


def test_poll_returns_as_soon_as_the_value_is_ready() -> None:
    clock = FakeClock()
    answers = iter([None, None, "trace"])
    assert poll(lambda: next(answers), timeout_s=90, interval_s=2, clock=clock) == "trace"
    assert clock.t == 4


def test_poll_gives_up_after_the_timeout() -> None:
    clock = FakeClock()
    with pytest.raises(TimeoutError):
        poll(lambda: None, timeout_s=90, interval_s=2, clock=clock)
    assert 90 <= clock.t <= 92
