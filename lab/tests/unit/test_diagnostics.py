from __future__ import annotations

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.domain.aggregate import AggregationContext, MetricSpec
from lab.domain.cost import call_cost
from lab.domain.diagnostics import metric_interval, overlapping_steps, variant_diagnostics
from lab.domain.types import SampleRecord
from tests.builders import PRICING, call, sample

SPECS = [
    MetricSpec(metric_defs.success_rate(), agg.rate("correct")),
    MetricSpec(metric_defs.latency_p95(), agg.latency_p(95)),
]
CTX = AggregationContext(pricing=PRICING)


def _records(n: int, gateway_factor: float | None = None) -> list[SampleRecord]:
    out: list[SampleRecord] = []
    for i in range(n):
        c = call()
        if gateway_factor is not None:
            usd = call_cost(c.usage, PRICING.models[c.upstream_model])
            c = c.model_copy(update={"gateway_cost_usd": usd * gateway_factor})
        out.append(sample(f"s{i}", scores={"correct": i % 2 == 0}, calls=[c]))
    return out


def _warnings(records: list[SampleRecord]) -> list[str]:
    raw = variant_diagnostics(records, SPECS, CTX, seed=1)["warnings"]
    return [str(w) for w in raw] if isinstance(raw, list) else []


def test_p95_over_fewer_than_20_samples_is_flagged() -> None:
    assert any("p95" in w for w in _warnings(_records(10)))
    assert not any("p95" in w for w in _warnings(_records(20)))


def test_cost_deviating_from_the_gateway_by_more_than_10_percent_is_flagged() -> None:
    assert not any("gateway" in w for w in _warnings(_records(20, 1.05)))
    assert any("gateway" in w for w in _warnings(_records(20, 1.25)))


def test_rates_get_wilson_intervals_and_overlaps_are_reported() -> None:
    interval = metric_interval(_records(20), SPECS[0], CTX, seed=1)
    assert interval is not None and 0 < interval[0] < 0.5 < interval[1] < 1
    overlaps = overlapping_steps(
        ["a", "b"],
        {"a": {"success_rate": (0.2, 0.6)}, "b": {"success_rate": (0.5, 0.9)}},
        ["success_rate"],
    )
    assert overlaps == ["a -> b: success_rate intervals overlap (difference may be noise)"]
