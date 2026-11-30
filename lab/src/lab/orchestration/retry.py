"""Transport retries (spec §5.5). Time spent in failed attempts and backoff is excluded from
latency; the caller adds `excluded_ms` to the sample."""

from __future__ import annotations

import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from lab.ports import Clock, TransportError


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 4
    base_delay_s: float = 0.5
    max_delay_s: float = 20.0


class TransportExhaustedError(Exception):
    def __init__(self, last: TransportError, attempts: int, excluded_ms: float) -> None:
        super().__init__(f"transport failed after {attempts} attempt(s): {last}")
        self.last = last
        self.attempts = attempts
        self.excluded_ms = excluded_ms


@dataclass(frozen=True)
class Attempted[T]:
    value: T
    attempts: int
    excluded_ms: float


def backoff_s(
    attempt: int, policy: RetryPolicy, rng: random.Random, retry_after: float | None
) -> float:
    """Exponential backoff with jitter in [0.5, 1.5); a server `Retry-After` wins if longer."""
    delay = min(policy.max_delay_s, policy.base_delay_s * 2.0 ** (attempt - 1))
    delay *= 0.5 + rng.random()
    return max(delay, retry_after or 0.0)


async def with_retries[T](
    call: Callable[[], Awaitable[T]], policy: RetryPolicy, clock: Clock, rng: random.Random
) -> Attempted[T]:
    excluded = 0.0
    for attempt in range(1, policy.max_attempts + 1):
        started = clock.monotonic_ms()
        try:
            value = await call()
        except TransportError as exc:
            excluded += clock.monotonic_ms() - started
            if attempt == policy.max_attempts:
                raise TransportExhaustedError(exc, attempt, excluded) from exc
            pause_started = clock.monotonic_ms()
            await clock.sleep(backoff_s(attempt, policy, rng, exc.retry_after_s))
            excluded += clock.monotonic_ms() - pause_started
            continue
        return Attempted(value, attempt, excluded)
    raise AssertionError("unreachable")
