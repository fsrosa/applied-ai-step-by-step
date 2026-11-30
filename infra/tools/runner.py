"""Layer 2: run a check plan in order, skip dependents of failures, poll async checks."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Protocol, TypeVar

from tools.derivers import CheckResult, CheckSpec, Status

T = TypeVar("T")


class Clock(Protocol):
    def now(self) -> float: ...
    def sleep(self, seconds: float) -> None: ...


class Probes(Protocol):
    def run_check(self, check_id: str) -> tuple[Status, str]:
        """Execute one check. Raising is reported as a failure, not a crash."""
        ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


def run(
    plan: Sequence[CheckSpec],
    probes: Probes,
    clock: Clock,
    on_result: Callable[[CheckResult], None] | None = None,
) -> list[CheckResult]:
    results: list[CheckResult] = []
    by_id: dict[str, CheckResult] = {}
    for spec in plan:
        start = clock.now()
        blocked = next((n for n in spec.needs if by_id.get(n) and by_id[n].status != "pass"), None)
        if spec.skip_reason:
            result = CheckResult(spec.id, "skip", 0.0, spec.skip_reason)
        elif blocked:
            outcome = "failed" if by_id[blocked].status == "fail" else "skipped"
            result = CheckResult(spec.id, "skip", 0.0, f"dependency {blocked} {outcome}")
        else:
            try:
                status, detail = probes.run_check(spec.id)
            except Exception as exc:  # noqa: BLE001 - one broken check must not hide the others
                status, detail = "fail", f"{type(exc).__name__}: {exc}"
            result = CheckResult(spec.id, status, clock.now() - start, detail)
        results.append(result)
        by_id[spec.id] = result
        if on_result:
            on_result(result)
    return results


def poll(fn: Callable[[], T | None], timeout_s: float, interval_s: float, clock: Clock) -> T:
    """Call `fn` until it returns a non-None value; raise TimeoutError after `timeout_s`."""
    deadline = clock.now() + timeout_s
    while True:
        value = fn()
        if value is not None:
            return value
        if clock.now() >= deadline:
            raise TimeoutError(f"not ready after {timeout_s:.0f}s")
        clock.sleep(interval_s)
