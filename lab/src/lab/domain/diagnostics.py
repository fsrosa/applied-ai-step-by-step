"""Run diagnostics for `lab report` and `VariantResult.diagnostics` (spec §5.2, §5.7).
Confidence intervals stay here: the contract has no field for them."""

from __future__ import annotations

import itertools
import math
from collections.abc import Collection, Sequence

from lab.domain import stats
from lab.domain.aggregate import AggregationContext, LatencyPercentile, MetricSpec, Rate, ok_records
from lab.domain.cost import PricingMissingError, record_cost
from lab.domain.types import JSON, JUDGE_ROLE, PricingTable, SampleRecord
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


def reasoning_warnings(
    records: Sequence[SampleRecord], reasoning_off: Collection[str]
) -> list[str]:
    """Aliases declared reasoning-off whose measured calls still produced reasoning tokens."""
    per_alias: dict[str, list[int]] = {}
    for r in ok_records(records):
        for c in r.calls:
            if c.kind == "chat" and c.alias in reasoning_off:
                per_alias.setdefault(c.alias, []).append(c.usage.reasoning_tokens)
    return [
        f"{alias}: {sum(tokens) / len(tokens):.1f} reasoning tokens per call on an alias"
        " declared reasoning off (models.toml)"
        for alias, tokens in sorted(per_alias.items())
        if any(tokens)
    ]


def surcharge_warning(records: Sequence[SampleRecord], pricing: PricingTable) -> str | None:
    """Calls the gateway billed at about a surcharge factor x the lab's price: the run (or part
    of it) fell in a provider surcharge window."""
    factors = {w.factor for w in pricing.surcharge_windows if w.factor > 1}
    if not factors:
        return None
    hits = 0
    for r in records:
        for c in r.calls:
            if c.gateway_cost_usd is None:
                continue
            try:
                usd = record_cost(c, pricing)
            except PricingMissingError:
                continue
            ratio = c.gateway_cost_usd / usd if usd > 0 else 0.0
            hits += any(abs(ratio - f) <= f * GATEWAY_COST_TOLERANCE for f in factors)
    if not hits:
        return None
    return (
        f"{hits} call(s) were billed at a surcharge multiple of the lab's price: part of the run"
        " fell in a surcharge window (cost chips use the lab's list price)"
    )


def variant_diagnostics(
    records: Sequence[SampleRecord],
    specs: Sequence[MetricSpec],
    ctx: AggregationContext,
    seed: int,
    reasoning_off: Collection[str] = (),
) -> dict[str, JSON]:
    ok = ok_records(records)
    prompt = sum(c.usage.prompt_tokens for r in ok for c in r.calls)
    cached = sum(c.usage.cached_prompt_tokens for r in ok for c in r.calls)
    chat_calls = [c for r in ok for c in r.calls if c.kind == "chat"]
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
    surcharge = surcharge_warning(records, ctx.pricing)
    if surcharge:
        warnings.append(surcharge)
    warnings += reasoning_warnings(records, reasoning_off)
    reasoning = (
        round(sum(c.usage.reasoning_tokens for c in chat_calls) / len(chat_calls), 6)
        if chat_calls
        else None
    )
    return {
        "samples": len(records),
        "ok": len(ok),
        "transport_error_rate": transport_error_rate(records),
        "crashes": sum(1 for r in records if r.status == "crash"),
        "cached_prompt_share": round(cached / prompt, 6) if prompt else None,
        "judge_cost_usd": round(judge, 6),
        "gateway_cost_max_deviation": round(worst, 6) if worst is not None else None,
        "reasoning_tokens_per_call": reasoning,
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
