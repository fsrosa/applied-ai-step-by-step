"""Run diagnostics for `lab report` and `VariantResult.diagnostics` (spec §5.2, §5.7).
Confidence intervals stay here: the contract has no field for them."""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence

from lab.domain import stats
from lab.domain.aggregate import AggregationContext, LatencyPercentile, MetricSpec, Rate, ok_records
from lab.domain.cost import PricingMissingError, record_cost
from lab.domain.types import JSON, JUDGE_ROLE, SampleRecord
from lab.domain.verification import transport_error_rate

SMALL_SAMPLE_FOR_P95 = 20
GATEWAY_COST_TOLERANCE = 0.10


def metric_interval(
    records: Sequence[SampleRecord], spec: MetricSpec, ctx: AggregationContext, seed: int
) -> tuple[float, float] | None:
    """Wilson interval for rates, seeded percentile bootstrap for everything else."""
    ok = ok_records(records)
    if isinstance(spec.aggregate, Rate):
        hits, n = spec.aggregate.counts(ok)
        return stats.wilson_interval(hits, n)

    def stat(indices: Sequence[float]) -> float | None:
        return spec.aggregate([ok[int(i)] for i in indices], ctx)

    return stats.bootstrap_ci([float(i) for i in range(len(ok))], stat, seed, n_resamples=500)


def variant_diagnostics(
    records: Sequence[SampleRecord],
    specs: Sequence[MetricSpec],
    ctx: AggregationContext,
    seed: int,
) -> dict[str, JSON]:
    ok = ok_records(records)
    prompt = sum(c.usage.prompt_tokens for r in ok for c in r.calls)
    cached = sum(c.usage.cached_prompt_tokens for r in ok for c in r.calls)
    judge = 0.0
    deviations: list[float] = []
    for r in records:
        for c in r.calls:
            try:
                usd = record_cost(c, ctx.pricing)
            except PricingMissingError:
                continue
            if c.role == JUDGE_ROLE:
                judge += usd
            if c.gateway_cost_usd is not None and usd > 0:
                deviations.append(abs(c.gateway_cost_usd - usd) / usd)
    intervals: dict[str, JSON] = {}
    for spec in specs:
        interval = metric_interval(records, spec, ctx, seed)
        intervals[spec.id] = (
            None if interval is None else [round(interval[0], 6), round(interval[1], 6)]
        )
    warnings: list[JSON] = []
    for spec in specs:
        agg = spec.aggregate
        if isinstance(agg, LatencyPercentile) and agg.q >= 95 and len(ok) < SMALL_SAMPLE_FOR_P95:
            warnings.append(f"{spec.id}: p{agg.q:g} over only {len(ok)} samples")
    worst = max(deviations, default=None)
    if worst is not None and worst > GATEWAY_COST_TOLERANCE:
        warnings.append(f"cost differs from the gateway's own figure by up to {worst:.0%}")
    return {
        "samples": len(records),
        "ok": len(ok),
        "transport_error_rate": transport_error_rate(records),
        "crashes": sum(1 for r in records if r.status == "crash"),
        "cached_prompt_share": round(cached / prompt, 6) if prompt else None,
        "judge_cost_usd": round(judge, 6),
        "gateway_cost_max_deviation": round(worst, 6) if worst is not None else None,
        "intervals": intervals,
        "warnings": warnings,
    }


def overlapping_steps(
    variant_order: Sequence[str],
    intervals: dict[str, dict[str, tuple[float, float] | None]],
    metric_ids: Sequence[str],
) -> list[str]:
    """Adjacent variants whose difference on a metric is within overlapping intervals."""
    out: list[str] = []
    for a, b in itertools.pairwise(variant_order):
        for m in metric_ids:
            ia, ib = intervals.get(a, {}).get(m), intervals.get(b, {}).get(m)
            if ia is None or ib is None:
                continue
            if ia[0] <= ib[1] and ib[0] <= ia[1] and not math.isclose(ia[0], ia[1]):
                out.append(f"{a} -> {b}: {m} intervals overlap (difference may be noise)")
    return out
