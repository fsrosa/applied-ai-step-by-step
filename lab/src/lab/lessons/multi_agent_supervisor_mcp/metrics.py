"""Chip definitions for the multi-agent lesson, in display order."""

from __future__ import annotations

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import MetricSpec


def _tool_ms_p50() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "tool_ms_p50",
            "label": "Tool call p50",
            "description": (
                "Median time of one domain tool call as seen by the agent, pooled over all"
                " calls: in-process function, or MCP round trip over stdio with a persistent"
                " session. Handoffs are timed separately and are not included."
            ),
            "format": "duration_ms",
            "precision": 1,
            "unit": None,
            "better": "down",
        }
    )


def _handoffs_per_task() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "handoffs_per_task",
            "label": "Handoffs / task",
            "description": (
                "Mean delegations from the supervisor or router to a worker per task;"
                " 0 for a single agent."
            ),
            "format": "decimal",
            "precision": 1,
            "unit": "handoffs",
            "better": "down",
        }
    )


METRICS = [
    MetricSpec(
        metric_defs.success_rate(
            label="Tasks solved",
            description=(
                "Share of goals where every domain is satisfied: the booked or named venue"
                " matches all goal constraints in the MultiWOZ database, booking details match,"
                " and requested details and booking references appear in the reply."
            ),
        ),
        agg.rate("solved"),
    ),
    MetricSpec(
        metric_defs.llm_calls_per_request(
            label="LLM calls / task",
            description="Mean model calls per task across all agents, triage included.",
        ),
        agg.llm_calls_per_request(roles=("generator",)),
    ),
    MetricSpec(
        metric_defs.tool_calls_per_task(
            description=(
                "Mean domain tool calls per task (find, get, book). Handoffs are not counted here."
            ),
        ),
        agg.mean_score("tool_calls"),
    ),
    MetricSpec(_handoffs_per_task(), agg.mean_score("handoffs")),
    MetricSpec(
        metric_defs.tokens_per_request(
            label="Tokens / task",
            description="Mean prompt + completion tokens over all model calls of a task.",
        ),
        agg.tokens_per_request(("generator",)),
    ),
    MetricSpec(metric_defs.latency_p50(), agg.latency_p(50)),
    MetricSpec(_tool_ms_p50(), agg.stage_latency_p("tool", 50, pooled=True)),
    MetricSpec(
        metric_defs.cost_per_1k(
            label="Cost / 1k tasks",
            description=(
                "Mean model cost of 1,000 tasks at OpenCode Go list prices, cached-prompt"
                " discount included."
            ),
        ),
        agg.cost_per_1k(("generator",)),
    ),
]
