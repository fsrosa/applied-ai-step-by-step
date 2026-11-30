"""Chip definitions in display order."""

from __future__ import annotations

from lesson_contract import MetricDef

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import MetricSpec


def _context_tokens() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "context_tokens",
            "label": "Context tokens",
            "description": (
                "Mean tokens across the top 5 chunks (o200k tokenizer): what a generator would"
                " read for each query."
            ),
            "format": "integer",
            "precision": 0,
            "unit": "tokens",
            "better": "down",
        }
    )


def _ingest_ms() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "ingest_ms_per_page",
            "label": "Ingest time / page",
            "description": (
                "Wall time to extract text (text layer, OCR or layout analysis) and chunk it,"
                " divided by pages. CPU only, one worker; embedding excluded."
            ),
            "format": "duration_ms",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )


def _gold_indexed() -> MetricDef:
    return MetricDef.model_validate(
        {
            "id": "gold_pages_indexed",
            "label": "Relevant pages indexed",
            "description": (
                "Share of each query's relevant pages that contribute at least 50 characters of"
                " text to the index. Text that is never extracted cannot be retrieved."
            ),
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "up",
        }
    )


METRICS = [
    MetricSpec(
        metric_defs.recall_at_k(
            5,
            description=(
                "Share of a query's relevant pages (human-verified, capped at 5) that appear among"
                " the pages of the top 5 retrieved chunks. Mean over queries."
            ),
        ),
        agg.mean_score("recall_at_5"),
    ),
    MetricSpec(
        metric_defs.mrr(
            label="MRR@10",
            description=(
                "Mean reciprocal rank of the first chunk that comes from a relevant page"
                " (0 when none in the top 10)."
            ),
        ),
        agg.mean_score("mrr"),
    ),
    MetricSpec(_gold_indexed(), agg.mean_score("gold_pages_indexed")),
    MetricSpec(_context_tokens(), agg.mean_score("context_tokens")),
    MetricSpec(_ingest_ms(), agg.mean_score("ingest_ms_per_page")),
]
