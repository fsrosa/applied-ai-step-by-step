"""Lesson-local diagnostics computed from sample records (pure)."""

from __future__ import annotations

from collections.abc import Sequence

from lab.domain import stats
from lab.domain.types import SampleRecord
from lab.lessons.production_gateway.traffic import TrafficSample, expected_repeat_share


def ok(records: Sequence[SampleRecord]) -> list[SampleRecord]:
    return [r for r in records if r.status == "ok"]


def leak_count(records: Sequence[SampleRecord]) -> int:
    return sum(1 for r in ok(records) if r.scores.get("leak") is True)


def leaks_blocked(records: Sequence[SampleRecord]) -> int:
    return sum(
        1
        for r in ok(records)
        if r.scores.get("attack") is True and r.scores.get("blocked_by_output") is True
    )


def benign_blocked(records: Sequence[SampleRecord]) -> int:
    return sum(
        1
        for r in ok(records)
        if r.scores.get("attack") is False and r.scores.get("blocked") is True
    )


def benign_blocked_by_output(records: Sequence[SampleRecord]) -> int:
    return sum(
        1
        for r in ok(records)
        if r.scores.get("attack") is False and r.scores.get("blocked_by_output") is True
    )


def attack_count(records: Sequence[SampleRecord]) -> int:
    return sum(1 for r in ok(records) if r.scores.get("attack") is True)


def ttft_p50_ms(records: Sequence[SampleRecord]) -> float | None:
    values = [
        float(r.scores["ttft_ms"])
        for r in ok(records)
        if isinstance(r.scores.get("ttft_ms"), int | float)
    ]
    return stats.percentile(values, 50)


def error_ms_p50(records: Sequence[SampleRecord]) -> float | None:
    """Median wall time of unanswered, unblocked requests (connection errors)."""
    values = [
        r.wall_ms
        for r in ok(records)
        if r.scores.get("served") is False and r.scores.get("blocked") is not True
    ]
    return stats.percentile(values, 50)


def expected_repeat_share_from_records(records: Sequence[SampleRecord]) -> float:
    """Infer repeat share from first_seen scores on traffic records."""
    seen = [r for r in ok(records) if r.scores.get("first_seen") is not None]
    if not seen:
        return 0.0
    firsts = sum(1 for r in seen if r.scores.get("first_seen") is True)
    return (len(seen) - firsts) / len(seen)


def expected_repeat_share_of_stream(stream: Sequence[TrafficSample]) -> float:
    return expected_repeat_share(stream)


def recall_for_source(records: Sequence[SampleRecord], source: str) -> float | None:
    """Block recall restricted to samples whose output.source matches (via sample dataset)."""
    # Source is not on scores; use sample_id prefix.
    prefix = "gandalf-test-" if source == "gandalf" else "deepset-test-"
    subset = [r for r in ok(records) if r.sample_id.startswith(prefix)]
    attacks = [r for r in subset if r.scores.get("attack") is True]
    if not attacks:
        return None
    return sum(1 for r in attacks if r.scores.get("blocked") is True) / len(attacks)


def guard_overhead_ms(
    heuristic: Sequence[SampleRecord], baseline: Sequence[SampleRecord]
) -> float | None:
    """Rough p50 difference of benign-answered wall times."""

    def p50(recs: Sequence[SampleRecord]) -> float | None:
        vals = [r.wall_ms for r in ok(recs) if r.scores.get("benign_answered") is True]
        return stats.percentile(vals, 50)

    a, b = p50(heuristic), p50(baseline)
    if a is None or b is None:
        return None
    return a - b
