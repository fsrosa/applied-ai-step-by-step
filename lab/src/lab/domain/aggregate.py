"""Standard aggregators (spec §5.3). The denominator is always the `ok` samples."""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Literal

from lesson_contract import MetricDef

from lab.domain import cost, stats
from lab.domain.types import PricingTable, SampleRecord, ScoreValue

ROUND_DECIMALS = 6


@dataclass(frozen=True)
class AggregationContext:
    pricing: PricingTable


type Aggregator = Callable[[Sequence[SampleRecord], AggregationContext], float | None]


@dataclass(frozen=True)
class MetricSpec:
    definition: MetricDef
    aggregate: Aggregator

    @property
    def id(self) -> str:
        return self.definition.id


def ok_records(records: Sequence[SampleRecord]) -> list[SampleRecord]:
    return [r for r in records if r.status == "ok"]


def _round(value: float | None) -> float | None:
    if value is None:
        return None
    rounded = round(value, ROUND_DECIMALS)
    return 0.0 if rounded == 0 else rounded


def aggregate_variant(
    records: Sequence[SampleRecord], specs: Sequence[MetricSpec], ctx: AggregationContext
) -> dict[str, float | None]:
    ok = ok_records(records)
    return {spec.id: _round(spec.aggregate(ok, ctx)) for spec in specs}


def _calls_for(
    record: SampleRecord, roles: Collection[str] | None, kind: str = "chat"
) -> list[float]:
    return [
        float(c.usage.total_tokens)
        for c in record.calls
        if c.kind == kind and cost.counts_role(c.role, roles)
    ]


def tokens_per_request(roles: Collection[str] | None = None) -> Aggregator:
    """Mean prompt + completion tokens over all chat calls of one request."""

    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        return stats.mean([math.fsum(_calls_for(r, roles)) for r in ok_records(records)])

    return agg


@dataclass(frozen=True)
class LatencyPercentile:
    """Percentile of request wall time (failed transport attempts excluded)."""

    q: float

    def __call__(self, records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        return stats.percentile([r.wall_ms for r in ok_records(records)], self.q)


def latency_p(q: float) -> Aggregator:
    return LatencyPercentile(q)


def stage_latency_p(stage: str, q: float, *, pooled: bool = False) -> Aggregator:
    """Percentile of a stage's duration. Per sample, the stage's occurrences are summed first;
    `pooled=True` takes the percentile over every occurrence instead (per-call tool latency).
    None when no sample ran the stage."""

    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        values: list[float] = []
        for r in ok_records(records):
            spans = r.stages.get(stage)
            if not spans:
                continue
            if pooled:
                values.extend(spans)
            else:
                values.append(math.fsum(spans))
        return stats.percentile(values, q) if values else None

    return agg


def ttft_p(
    q: float, which: Literal["first", "final"] = "final", roles: Collection[str] = ("generator",)
) -> Aggregator:
    """Request-level time to first token: `first` = first call of the request; `final` = the
    first token of the last generator call, measured from the start of the request."""

    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        values: list[float] = []
        for r in ok_records(records):
            calls = [c for c in r.calls if c.kind == "chat" and c.role in roles]
            if not calls:
                continue
            call = calls[0] if which == "first" else calls[-1]
            if call.ttft_ms is not None:
                values.append(call.offset_ms + call.ttft_ms)
        return stats.percentile(values, q)

    return agg


def cost_per_1k(roles: Collection[str] | None = None) -> Aggregator:
    def agg(records: Sequence[SampleRecord], ctx: AggregationContext) -> float | None:
        return cost.cost_per_1k(ok_records(records), ctx.pricing, roles)

    return agg


def _score_values(records: Sequence[SampleRecord], key: str) -> list[ScoreValue]:
    return [r.scores.get(key) for r in ok_records(records)]


@dataclass(frozen=True)
class Rate:
    """Share of samples whose score is `equals`; `None` scores are excluded."""

    score_key: str
    equals: bool = True

    def counts(self, records: Sequence[SampleRecord]) -> tuple[int, int]:
        values = [v for v in _score_values(records, self.score_key) if v is not None]
        return sum(1 for v in values if bool(v) is self.equals), len(values)

    def __call__(self, records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        hits, n = self.counts(records)
        return hits / n if n else None


def rate(score_key: str, equals: bool = True) -> Aggregator:
    return Rate(score_key, equals)


def mean_score(score_key: str) -> Aggregator:
    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        values = [float(v) for v in _score_values(records, score_key) if v is not None]
        return stats.mean(values)

    return agg


def llm_calls_per_request(roles: Collection[str] = ("generator",)) -> Aggregator:
    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        return stats.mean(
            [
                float(sum(1 for c in r.calls if c.kind == "chat" and c.role in roles))
                for r in ok_records(records)
            ]
        )

    return agg


def tool_calls_per_task() -> Aggregator:
    def agg(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        return stats.mean([float(r.tool_calls) for r in ok_records(records)])

    return agg


recall_at_k = mean_score
mrr = mean_score
