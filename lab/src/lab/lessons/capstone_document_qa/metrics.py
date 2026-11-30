"""Chip definitions in display order."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import MetricSpec

try:
    RAGAS_VERSION = version("ragas")
except PackageNotFoundError:
    RAGAS_VERSION = "not installed"


def _answer_correctness() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "answer_correctness",
            "label": "Answer correctness",
            "description": (
                "Ragas answer correctness against the Qasper reference answer, on answerable"
                " questions. An abstention scores 0. Judged by an LLM from a different model"
                f" family (ragas {RAGAS_VERSION}, FactualCorrectness F1)."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _citation_accuracy() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "citation_accuracy",
            "label": "Citation accuracy",
            "description": (
                "Share of answered, answerable questions whose citations are all valid excerpt"
                " ids and include at least one excerpt that contains the human-marked evidence."
                " Measured only on steps that cite."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _abstention_accuracy() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "abstention_accuracy",
            "label": "Abstention accuracy",
            "description": (
                "Share of questions where the assistant answered or abstained correctly: answer"
                " when the paper answers it, abstain when it does not. Half the questions are"
                " unanswerable, so this equals balanced accuracy; real users ask fewer"
                " unanswerable questions."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


METRICS = [
    MetricSpec(_answer_correctness(), agg.mean_score("answer_correctness")),
    MetricSpec(_citation_accuracy(), agg.mean_score("citation_accuracy")),
    MetricSpec(_abstention_accuracy(), agg.mean_score("abstention_accuracy")),
    MetricSpec(
        metric_defs.latency_p50(
            description=(
                "Median time from question to final response, including retrieval, rerank,"
                " guardrails and retries. Excludes evaluation."
            ),
        ),
        agg.latency_p(50),
    ),
    MetricSpec(
        metric_defs.cost_per_1k(
            description=(
                "Model cost for 1,000 requests at the gateway's prices: query embedding, rerank"
                " and generation including retries. Excludes ingestion and evaluation."
            ),
        ),
        agg.cost_per_1k(roles=("generator", "embedder", "reranker")),
    ),
    MetricSpec(
        metric_defs.llm_calls_per_request(
            description=(
                "Mean number of generation calls per request. The gate can skip the call (0);"
                " a failed citation check triggers one retry (2)."
            ),
        ),
        agg.llm_calls_per_request(roles=("generator",)),
    ),
]
