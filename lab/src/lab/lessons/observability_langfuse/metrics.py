"""Eight chips (spec §5). Read-back aggregators use enrichment scores. Pure."""

from __future__ import annotations

from collections.abc import Sequence

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs, stats
from lab.lesson_api import AggregationContext, MetricSpec, SampleRecord

ROLES = ("classifier", "drafter")


def _def(
    id: str,
    label: str,
    description: str,
    format: str,
    precision: int,
    better: str,
) -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": id,
            "label": label,
            "description": description,
            "format": format,
            "precision": precision,
            "unit": None,
            "better": better,
        }
    )


def span_p50(score_key: str) -> agg.Aggregator:
    """Median of an enrichment span score over samples with a complete trace; null otherwise."""

    def aggregate(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
        values = [
            float(v)
            for r in agg.ok_records(records)
            if r.scores.get("trace_complete") is True
            and (v := r.scores.get(score_key)) is not None
            and isinstance(v, int | float)
            and not isinstance(v, bool)
        ]
        return stats.percentile(values, 50) if values else None

    return aggregate


def traced_share(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
    ok = agg.ok_records(records)
    if not ok:
        return None
    # Prefer enrichment completeness; fall back to SampleRecord.traced when enrichment absent
    # (unit tests without enrichment fixtures).
    if any("trace_complete" in r.scores for r in ok):
        hits = sum(1 for r in ok if r.scores.get("trace_complete") is True)
    else:
        hits = sum(1 for r in ok if r.traced)
    return hits / len(ok)


def prompt_linked_share(records: Sequence[SampleRecord], _: AggregationContext) -> float | None:
    ok = agg.ok_records(records)
    if not ok:
        return None
    linked = 0.0
    calls = 0.0
    for r in ok:
        if (n := r.scores.get("generations_prompt_linked")) is not None:
            linked += float(n)
        lab = r.scores.get("lab_llm_calls")
        if lab is not None:
            calls += float(lab)
        else:
            calls += float(sum(1 for c in r.calls if c.kind == "chat" and c.role in ROLES))
    if calls <= 0:
        return 0.0
    return linked / calls


METRICS = [
    MetricSpec(
        metric_defs.latency_p50(
            description="Median end-to-end request time for the triage pipeline."
        ),
        agg.latency_p(50),
    ),
    MetricSpec(
        metric_defs.latency_p95(description="95th percentile end-to-end request time (n ≥ 20)."),
        agg.latency_p(95),
    ),
    MetricSpec(
        _def(
            "classify_p50_ms",
            "Classify span p50",
            "Median classify-span duration from Langfuse observations (complete traces only).",
            "duration_ms",
            0,
            "down",
        ),
        span_p50("span_ms_classify"),
    ),
    MetricSpec(
        _def(
            "draft_p50_ms",
            "Draft span p50",
            "Median draft-span duration from Langfuse observations (complete traces only).",
            "duration_ms",
            0,
            "down",
        ),
        span_p50("span_ms_draft"),
    ),
    MetricSpec(
        metric_defs.cost_per_1k(
            description=(
                "Model cost of 1,000 triage requests at OpenCode Go list prices"
                " (classifier + drafter)."
            )
        ),
        agg.cost_per_1k(roles=ROLES),
    ),
    MetricSpec(
        _def(
            "intent_accuracy",
            "Intent accuracy",
            "Share of messages whose predicted intent matches the Banking77 gold label.",
            "percent",
            0,
            "up",
        ),
        agg.rate("intent_correct"),
    ),
    MetricSpec(
        _def(
            "traced_share",
            "Requests traced",
            "Share of requests whose Langfuse trace has the root, three stage spans and two"
            " generations with usage.",
            "percent",
            0,
            "up",
        ),
        traced_share,
    ),
    MetricSpec(
        _def(
            "prompt_linked_share",
            "Prompt-linked calls",
            "Share of lab LLM calls whose Langfuse generation carries a prompt name and version.",
            "percent",
            0,
            "up",
        ),
        prompt_linked_share,
    ),
]
