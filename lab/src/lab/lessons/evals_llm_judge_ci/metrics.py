"""The six chips. Calibration metrics are null on system-under-test variants and vice versa,
because their score keys are absent there."""

from __future__ import annotations

import math
from collections.abc import Sequence

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.lesson_api import AggregationContext, MetricSpec, SampleRecord

JUDGE = ("judge",)
GENERATOR = ("generator",)


def _def(
    id: str,
    label: str,
    description: str,
    format: str,
    precision: int,
    better: str,
    unit: str | None = None,
) -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": id,
            "label": label,
            "description": description,
            "format": format,
            "precision": precision,
            "unit": unit,
            "better": better,
        }
    )


def _sum(records: Sequence[SampleRecord], key: str) -> float | None:
    values = [v for r in agg.ok_records(records) if (v := r.scores.get(key)) is not None]
    return math.fsum(float(v) for v in values) if values else None


def ratio(numerator: str, denominator: str) -> agg.Aggregator:
    """Σ numerator / Σ denominator over ok records; None when the keys are absent or Σ is 0."""

    def aggregate(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        top, bottom = _sum(records, numerator), _sum(records, denominator)
        if top is None or not bottom:
            return None
        return top / bottom

    return aggregate


def judge_calls_per_item(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
    items = _sum(records, "items")
    if not items:
        return None
    calls = sum(
        1 for r in agg.ok_records(records) for c in r.calls if c.kind == "chat" and c.role in JUDGE
    )
    return calls / items


_judge_cost_per_sample = agg.cost_per_1k(JUDGE)
_gen_cost_per_sample = agg.cost_per_1k(GENERATOR)


def judge_cost_per_1k_items(
    records: Sequence[SampleRecord], ctx: AggregationContext
) -> float | None:
    ok = agg.ok_records(records)
    items = _sum(ok, "items")
    per_sample = _judge_cost_per_sample(ok, ctx)
    if not items or per_sample is None:
        return None
    return per_sample * len(ok) / items


def gen_cost_per_1k(records: Sequence[SampleRecord], ctx: AggregationContext) -> float | None:
    ok = agg.ok_records(records)
    if not any(c.role in GENERATOR for r in ok for c in r.calls):
        return None
    return _gen_cost_per_sample(ok, ctx)


METRICS = [
    MetricSpec(
        _def(
            "catch_rate",
            "Unfaithful caught",
            "Share of summaries the expert raters judged unfaithful that the judge also flags.",
            "percent",
            0,
            "up",
        ),
        ratio("unf_caught", "unf_judged"),
    ),
    MetricSpec(
        _def(
            "false_alarm_rate",
            "False alarms",
            "Share of summaries the expert raters judged faithful that the judge flags anyway.",
            "percent",
            0,
            "down",
        ),
        ratio("fa_flagged", "fa_judged"),
    ),
    MetricSpec(
        _def(
            "faithful_rate",
            "Faithful summaries",
            "Share of the summarizer's own summaries that the rubric judge passes as faithful.",
            "percent",
            0,
            "up",
        ),
        agg.rate("faithful"),
    ),
    MetricSpec(
        _def(
            "judge_calls_per_item",
            "Judge calls / item",
            "Mean number of judge model calls needed to judge one summary.",
            "decimal",
            1,
            "down",
            "calls",
        ),
        judge_calls_per_item,
    ),
    MetricSpec(
        _def(
            "judge_cost_per_1k_usd",
            "Judge cost / 1k items",
            "Judge model cost for 1,000 judged summaries, at OpenCode Go list prices.",
            "usd",
            2,
            "down",
        ),
        judge_cost_per_1k_items,
    ),
    MetricSpec(
        _def(
            "gen_cost_per_1k_usd",
            "Summary cost / 1k",
            "Summarizer model cost for 1,000 summaries, at OpenCode Go list prices.",
            "usd",
            2,
            "down",
        ),
        gen_cost_per_1k,
    ),
]
