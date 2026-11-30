"""The lesson's seven chips (spec §4), in display order."""

from __future__ import annotations

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import MetricSpec

ROLES = ("generator",)
COST_ROLES = ("generator", "embedder")

SCHEMA_VIOLATIONS = MetricDef(
    id="schema_violation_rate",
    label="Schema violations",
    description=(
        "Share of requests whose final call parsed but broke the function's spec (unknown"
        " function, missing or unknown argument, wrong type, value outside the enum)."
    ),
    format="percent",
    precision=1,
    unit=None,
    better="down",
)

METRICS = [
    MetricSpec(
        metric_defs.parse_failure_rate(
            description=(
                "Share of requests whose final answer has no `{name, arguments}` JSON object"
                " (text) or no tool call (tools)."
            )
        ),
        agg.rate("parsed", equals=False),
    ),
    MetricSpec(SCHEMA_VIOLATIONS, agg.rate("off_spec")),
    MetricSpec(
        metric_defs.success_rate(
            label="Correct calls",
            description=(
                "Share of requests whose call matches the BFCL ground truth: right function,"
                " every argument among the accepted values."
            ),
        ),
        agg.rate("correct"),
    ),
    MetricSpec(
        metric_defs.latency_p50(
            description="Median request time: validation retries and the tool loop included."
        ),
        agg.latency_p(50),
    ),
    MetricSpec(metric_defs.tokens_per_request(), agg.tokens_per_request(roles=ROLES)),
    MetricSpec(
        metric_defs.cost_per_1k(
            description=(
                "Model cost of 1,000 requests at OpenCode Go list prices, question embeddings"
                " included."
            )
        ),
        agg.cost_per_1k(roles=COST_ROLES),
    ),
    MetricSpec(metric_defs.llm_calls_per_request(), agg.llm_calls_per_request(roles=ROLES)),
]
