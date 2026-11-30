"""Diagnostics quoted in prose and scenes, computed from cached records (pure)."""

from __future__ import annotations

import statistics
from collections.abc import Callable, Sequence

from lab.lesson_api import LessonResults, SampleRecord


def ok(records: Sequence[SampleRecord]) -> list[SampleRecord]:
    return [r for r in records if r.status == "ok"]


def is_rare(record: SampleRecord) -> bool:
    return record.scores.get("has_rare_term") is True


def is_common(record: SampleRecord) -> bool:
    return record.scores.get("has_rare_term") is False


def slice_mean(
    records: Sequence[SampleRecord], score_key: str, where: Callable[[SampleRecord], bool]
) -> float | None:
    values = [
        float(v) for r in ok(records) if where(r) and (v := r.scores.get(score_key)) is not None
    ]
    return statistics.fmean(values) if values else None


def rare_share(records: Sequence[SampleRecord]) -> float | None:
    rows = ok(records)
    return sum(1 for r in rows if is_rare(r)) / len(rows) if rows else None


def call_latency_p50(records: Sequence[SampleRecord], kind: str) -> float | None:
    """Median latency of one call kind (`rerank`, `embed`, `chat`) over every occurrence."""
    values = [c.latency_ms for r in ok(records) for c in r.calls if c.kind == kind]
    return statistics.median(values) if values else None


def lexical_gap_example(
    results: LessonResults, vector: str = "vector_only", lexical: str = "bm25_only"
) -> tuple[SampleRecord, SampleRecord] | None:
    """The first rare-term question, in the seeded selection order, where vector search found no
    relevant abstract in its top 10 and BM25 found at least one."""
    by_id = {r.sample_id: r for r in ok(results.variants[lexical].records)}
    for v in ok(results.variants[vector].records):
        b = by_id.get(v.sample_id)
        if b is None or not is_rare(v):
            continue
        if v.scores.get("recall_at_10") == 0 and (b.scores.get("recall_at_10") or 0) > 0:
            return v, b
    return None
