"""Clocks. `VirtualClock` keeps simulated time per asyncio task so fake latencies are
deterministic regardless of concurrency."""

from __future__ import annotations

import asyncio
import contextvars
import datetime as dt
import time


class SystemClock:
    def fork(self) -> None:
        return None

    def now(self) -> dt.datetime:
        return dt.datetime.now(dt.UTC)

    def monotonic_ms(self) -> float:
        return time.perf_counter_ns() / 1e6

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


class VirtualClock:
    """`sleep` advances the calling task's own timeline instantly. Each asyncio task starts at
    the time its parent had when it was created (tasks copy the context)."""

    def __init__(self, start: dt.datetime | None = None) -> None:
        self._start = start or dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.UTC)
        self._elapsed: contextvars.ContextVar[list[float] | None] = contextvars.ContextVar(
            f"virtual_clock_{id(self)}", default=None
        )
        self._root = [0.0]
        self.slept: list[float] = []

    def _cell(self) -> list[float]:
        cell = self._elapsed.get()
        if cell is None:
            return self._root
        return cell

    def fork(self) -> None:
        """Give the current task its own timeline, starting at the current time."""
        self._elapsed.set([self._cell()[0]])

    def now(self) -> dt.datetime:
        return self._start + dt.timedelta(milliseconds=self._cell()[0])

    def monotonic_ms(self) -> float:
        return self._cell()[0]

    def advance(self, ms: float) -> None:
        self._cell()[0] += ms

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.advance(seconds * 1000)
        await asyncio.sleep(0)
