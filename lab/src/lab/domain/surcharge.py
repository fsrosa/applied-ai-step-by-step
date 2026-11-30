"""Provider surcharge windows (`[[surcharge_windows]]` in pricing.toml). Pure.

A live run refuses to start inside a window that applies to one of its upstream models, so
cost chips never depend on the hour the run happened to start.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Collection, Sequence

from lab.domain.types import SurchargeWindow, minute_span, weekdays


def applies(window: SurchargeWindow, models: Collection[str]) -> bool:
    return not window.models or bool(set(window.models) & set(models))


def _intervals(window: SurchargeWindow, day: dt.date) -> list[tuple[dt.datetime, dt.datetime]]:
    if day.weekday() not in weekdays(window.days):
        return []
    midnight = dt.datetime(day.year, day.month, day.day, tzinfo=dt.UTC)
    out = []
    for span in window.utc:
        start, end = minute_span(span)
        out.append((midnight + dt.timedelta(minutes=start), midnight + dt.timedelta(minutes=end)))
    return out


def active_window(
    now: dt.datetime, windows: Sequence[SurchargeWindow], models: Collection[str]
) -> SurchargeWindow | None:
    """The window `now` falls in, among those that apply to `models`."""
    return first_overlap(now, now, windows, models)


def first_overlap(
    start: dt.datetime,
    end: dt.datetime,
    windows: Sequence[SurchargeWindow],
    models: Collection[str],
) -> SurchargeWindow | None:
    """The first applicable window that intersects [start, end] (instants in any timezone)."""
    start, end = start.astimezone(dt.UTC), end.astimezone(dt.UTC)
    best: tuple[dt.datetime, SurchargeWindow] | None = None
    day = start.date() - dt.timedelta(days=1)
    while day <= end.date():
        for w in windows:
            if not applies(w, models):
                continue
            for lo, hi in _intervals(w, day):
                if lo <= end and start < hi:
                    hit = max(lo, start)
                    if best is None or hit < best[0]:
                        best = (hit, w)
        day += dt.timedelta(days=1)
    return best[1] if best else None
