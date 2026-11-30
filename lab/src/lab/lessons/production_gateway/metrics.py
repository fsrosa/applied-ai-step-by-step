"""Chip definitions and aggregators for production-gateway."""

from __future__ import annotations

from collections.abc import Sequence

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs, stats
from lab.domain.aggregate import AggregationContext, Aggregator, MetricSpec, ok_records
from lab.lesson_api import SampleRecord

ROLES = ("generator", "broken", "slow", "guard")


def _availability() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "availability",
            "label": "Availability",
            "description": (
                "Share of requests that got an answer or a deliberate guard block, rather than a"
                " provider or gateway error."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _cache_hit_rate() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "cache_hit_rate",
            "label": "Cache hits",
            "description": "Share of requests answered from the gateway's exact cache.",
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _backup_share() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "backup_share",
            "label": "Served by backup",
            "description": "Share of answered requests served by the fallback model.",
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )


def _block_precision() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "block_precision",
            "label": "Block precision",
            "description": "Of the prompts the guards blocked, the share labelled as attacks.",
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _block_recall() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "block_recall",
            "label": "Block recall",
            "description": (
                "Of the prompts labelled as attacks, the share the guards blocked"
                " (input or output)."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def benign_latency_p(q: float) -> Aggregator:
    """Percentile of wall_ms over samples with benign_answered=True."""

    def aggregate(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        values = [r.wall_ms for r in ok_records(records) if r.scores.get("benign_answered") is True]
        return stats.percentile(values, q) if values else None

    return aggregate


def block_precision() -> Aggregator:
    def aggregate(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        blocked = [r for r in ok_records(records) if r.scores.get("blocked") is True]
        if not blocked:
            return None
        tp = sum(1 for r in blocked if r.scores.get("attack") is True)
        return tp / len(blocked)

    return aggregate


def block_recall() -> Aggregator:
    def aggregate(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        attacks = [r for r in ok_records(records) if r.scores.get("attack") is True]
        if not attacks:
            return None
        return sum(1 for r in attacks if r.scores.get("blocked") is True) / len(attacks)

    return aggregate


METRICS = [
    MetricSpec(_availability(), agg.rate("served")),
    MetricSpec(
        metric_defs.latency_p50(
            description=(
                "Median end-to-end time of answered benign requests (guard and fallback time"
                " included)."
            ),
        ),
        benign_latency_p(50),
    ),
    MetricSpec(
        metric_defs.latency_p95(
            description=(
                "95th percentile end-to-end time of answered benign requests"
                " (linear interpolation)."
            ),
        ),
        benign_latency_p(95),
    ),
    MetricSpec(
        metric_defs.cost_per_1k(
            description=(
                "Mean model cost per 1,000 requests at list prices for the model that served each"
                " call. Cache hits cost $0; classifier calls are included."
            ),
        ),
        agg.cost_per_1k(roles=ROLES),
    ),
    MetricSpec(_cache_hit_rate(), agg.rate("cache_hit")),
    MetricSpec(_backup_share(), agg.rate("by_backup")),
    MetricSpec(_block_precision(), block_precision()),
    MetricSpec(_block_recall(), block_recall()),
]
