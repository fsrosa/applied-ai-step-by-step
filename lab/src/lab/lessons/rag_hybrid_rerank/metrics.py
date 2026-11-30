"""Chip definitions, in display order, and their aggregators."""

from __future__ import annotations

from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError, version

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.domain.aggregate import Aggregator
from lab.lesson_api import AggregationContext, MetricSpec, SampleRecord

try:
    RAGAS_VERSION = version("ragas")
except PackageNotFoundError:  # the `eval` extra is not installed
    RAGAS_VERSION = "not installed"

GENERATION_ONLY = "Measured only on steps that generate answers."


def only_if_generated(inner: Aggregator) -> Aggregator:
    """None when no sample called the generator: retrieval-only steps show a dash."""

    def wrapped(records: Sequence[SampleRecord], ctx: AggregationContext) -> float | None:
        generated = any(c.role == "generator" for r in records for c in r.calls)
        return inner(records, ctx) if generated else None

    return wrapped


def _answer_correctness() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "answer_correctness",
            "label": "Answer correctness",
            "description": (
                "Ragas factual correctness (F1 of the claims shared by the answer and the BioASQ"
                f" reference answer, ragas {RAGAS_VERSION}), judged by an LLM from a different"
                f" model family. {GENERATION_ONLY}"
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


def _retrieval_p50() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "retrieval_p50_ms",
            "label": "Retrieval p50",
            "description": (
                "Median time from question to final top-10 list: query embedding, vector and BM25"
                " search, fusion and rerank, as applicable."
            ),
            "format": "duration_ms",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )


METRICS = [
    MetricSpec(
        metric_defs.recall_at_k(
            10,
            description=(
                "Share of a question's relevant abstracts found in the top 10 results, capped at"
                " 10 (BioASQ judgments). Mean over questions."
            ),
        ),
        agg.mean_score("recall_at_10"),
    ),
    MetricSpec(
        metric_defs.mrr(
            label="MRR@10",
            description=(
                "Mean reciprocal rank of the first relevant abstract in the top 10 (0 when none)."
            ),
        ),
        agg.mean_score("mrr"),
    ),
    MetricSpec(
        metric_defs.faithfulness(
            description=(
                "Ragas faithfulness: share of claims in the answer supported by the 5 abstracts"
                " sent to the model, judged by an LLM from a different model family."
                f" {GENERATION_ONLY}"
            ),
        ),
        only_if_generated(agg.mean_score("faithfulness")),
    ),
    MetricSpec(_answer_correctness(), only_if_generated(agg.mean_score("answer_correctness"))),
    MetricSpec(_retrieval_p50(), agg.stage_latency_p("retrieval", 50)),
    MetricSpec(
        metric_defs.latency_p50(
            description=(
                "Median end-to-end time from question to answer (retrieval + generation)."
                f" Excludes evaluation. {GENERATION_ONLY}"
            ),
        ),
        only_if_generated(agg.latency_p(50)),
    ),
    MetricSpec(
        metric_defs.cost_per_1k(
            label="Cost / 1k questions",
            description=(
                "Model cost for 1,000 questions at OpenCode Go list prices: query embedding,"
                f" rerank and generation. Excludes indexing and evaluation. {GENERATION_ONLY}"
            ),
        ),
        only_if_generated(agg.cost_per_1k(roles=("generator", "embedder", "reranker"))),
    ),
]
