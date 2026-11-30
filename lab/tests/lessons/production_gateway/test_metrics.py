"""Aggregators: null precision, benign latency, cache-hit cost."""

from __future__ import annotations

from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.lessons.production_gateway.metrics import METRICS
from tests.builders import call, sample
from tests.lessons.production_gateway.fixtures import CTX, PRICING


def test_precision_is_empty_when_nothing_is_blocked() -> None:
    records = [
        sample(
            f"g{i}",
            stratum="guard_eval",
            scores={
                "served": True,
                "benign_answered": True,
                "blocked": False,
                "attack": False,
                "cache_hit": None,
                "by_backup": None,
            },
            wall_ms=1000,
        )
        for i in range(5)
    ]
    metrics = aggregate_variant(records, METRICS, CTX)
    assert metrics["block_precision"] is None
    assert metrics["block_recall"] is None  # no attacks


def test_latency_ignores_blocked_and_failed_requests() -> None:
    records = [
        sample(
            "ok",
            scores={"served": True, "benign_answered": True, "blocked": False, "attack": False},
            wall_ms=1000,
        ),
        sample(
            "blocked",
            scores={"served": True, "benign_answered": False, "blocked": True, "attack": True},
            wall_ms=20,
        ),
        sample(
            "fail",
            scores={"served": False, "benign_answered": False, "blocked": False, "attack": False},
            wall_ms=50,
        ),
    ]
    metrics = aggregate_variant(records, METRICS, CTX)
    assert metrics["latency_p50_ms"] == 1000.0


def test_cost_counts_cache_hits_as_free() -> None:
    hit = sample(
        "hit",
        scores={"served": True, "benign_answered": True, "cache_hit": True, "by_backup": False},
        calls=[call(cache_hit=True, prompt=90, completion=40)],
        wall_ms=50,
    )
    miss = sample(
        "miss",
        scores={"served": True, "benign_answered": True, "cache_hit": False, "by_backup": False},
        calls=[call(cache_hit=False, prompt=90, completion=40)],
        wall_ms=900,
    )
    metrics = aggregate_variant([hit, miss], METRICS, AggregationContext(pricing=PRICING))
    only_miss = aggregate_variant([miss, miss], METRICS, AggregationContext(pricing=PRICING))
    assert metrics["cost_per_1k_usd"] is not None
    assert only_miss["cost_per_1k_usd"] is not None
    assert metrics["cost_per_1k_usd"] < only_miss["cost_per_1k_usd"]
    assert metrics["cache_hit_rate"] == 0.5
