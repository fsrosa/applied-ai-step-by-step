"""Chip definitions in display order, with aggregators over ok samples."""

from __future__ import annotations

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import MetricSpec


def _wrong_write_rate() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "wrong_write_rate",
            "label": "Wrong writes",
            "description": (
                "Share of tasks where at least one executed write matches no expected write"
                " (tool name and normalized arguments)."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )


def _interventions() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "interventions_per_task",
            "label": "Reviewer rejections",
            "description": (
                "Mean writes rejected by the scripted reviewer per task. Empty where no approval"
                " gate exists."
            ),
            "format": "decimal",
            "precision": 2,
            "unit": "per task",
            "better": "down",
        }
    )


def _limit_stop_rate() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "limit_stop_rate",
            "label": "Budget stops",
            "description": (
                "Share of tasks ended by the step budget or error cap (by the recursion limit of"
                " 50 where no budget exists)."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )


METRICS = [
    MetricSpec(
        metric_defs.success_rate(
            label="Tasks solved",
            description=(
                "Share of tasks whose final store state equals τ-bench's expected state and whose"
                " reply contains every required output (τ-bench reward, single-shot runs)."
            ),
        ),
        agg.rate("solved"),
    ),
    MetricSpec(_wrong_write_rate(), agg.rate("wrong_write")),
    MetricSpec(_interventions(), agg.mean_score("interventions")),
    MetricSpec(
        metric_defs.tool_calls_per_task(
            description=(
                "Mean tool calls the model requested per task, including rejected, failed and"
                " post-crash repeated calls."
            ),
        ),
        agg.mean_score("tool_calls"),
    ),
    MetricSpec(
        metric_defs.tokens_per_request(
            label="Tokens / task",
            description=(
                "Mean prompt + completion tokens over all LLM calls of a task, crashed attempts"
                " included."
            ),
        ),
        agg.tokens_per_request(roles=("generator",)),
    ),
    MetricSpec(
        metric_defs.latency_p50(
            description=(
                "Median wall time per task including crash recovery. The scripted reviewer answers"
                " instantly; human wait time is excluded."
            ),
        ),
        agg.latency_p(50),
    ),
    MetricSpec(
        metric_defs.cost_per_1k(
            label="Cost / 1k tasks",
            description=(
                "Mean model cost of 1,000 tasks at OpenCode Go list prices, cached-prompt discount"
                " included."
            ),
        ),
        agg.cost_per_1k(roles=("generator",)),
    ),
    MetricSpec(_limit_stop_rate(), agg.rate("budget_stop")),
]
