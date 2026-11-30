"""Contract `MetricDef`s with canonical ids, formats and direction. Lessons may override the label
and description; ids, formats and direction stay canonical so the site's chips compare."""

from __future__ import annotations

from lesson_contract import MetricDef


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


def parse_failure_rate(
    label: str = "Parse failures",
    description: str = "Share of responses that could not be parsed into the expected output.",
) -> MetricDef:
    return _def("parse_failure_rate", label, description, "percent", 1, "down")


def success_rate(
    label: str = "Success rate",
    description: str = "Share of requests whose final output is correct.",
) -> MetricDef:
    return _def("success_rate", label, description, "percent", 0, "up")


def latency_p50(
    label: str = "Latency p50",
    description: str = "Median end-to-end request time, semantic retries included.",
) -> MetricDef:
    return _def("latency_p50_ms", label, description, "duration_ms", 0, "down")


def latency_p95(
    label: str = "Latency p95",
    description: str = "95th percentile end-to-end request time.",
) -> MetricDef:
    return _def("latency_p95_ms", label, description, "duration_ms", 0, "down")


def ttft_p50(
    label: str = "TTFT p50",
    description: str = "Median time until the first token of the final answer.",
) -> MetricDef:
    return _def("ttft_p50_ms", label, description, "duration_ms", 0, "down")


def tokens_per_request(
    label: str = "Tokens / request",
    description: str = "Mean prompt + completion tokens across all LLM calls of one request.",
) -> MetricDef:
    return _def("tokens_per_request", label, description, "integer", 0, "down", "tokens")


def cost_per_1k(
    label: str = "Cost / 1k requests",
    description: str = "Mean model cost for 1,000 requests at the configured prices.",
) -> MetricDef:
    return _def("cost_per_1k_usd", label, description, "usd", 2, "down")


def llm_calls_per_request(
    label: str = "LLM calls / request",
    description: str = "Mean number of model calls per request (retries and loop turns included).",
) -> MetricDef:
    return _def("llm_calls_per_request", label, description, "decimal", 2, "down", "calls")


def tool_calls_per_task(
    label: str = "Tool calls / task",
    description: str = "Mean number of tool executions per task.",
) -> MetricDef:
    return _def("tool_calls_per_task", label, description, "decimal", 1, "down", "calls")


def recall_at_k(k: int, label: str | None = None, description: str | None = None) -> MetricDef:
    return _def(
        f"recall_at_{k}",
        label or f"Recall@{k}",
        description or f"Share of relevant documents found in the top {k}.",
        "percent",
        0,
        "up",
    )


def mrr(
    label: str = "MRR",
    description: str = "Mean reciprocal rank of the first relevant document.",
) -> MetricDef:
    return _def("mrr", label, description, "decimal", 2, "up")


def faithfulness(
    label: str = "Faithfulness",
    description: str = "Share of answer claims supported by the retrieved context (judge).",
) -> MetricDef:
    return _def("faithfulness", label, description, "percent", 0, "up")
