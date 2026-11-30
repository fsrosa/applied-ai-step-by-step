"""Lesson-local helpers on top of lab.authoring (EXT-19)."""

from __future__ import annotations

from lesson_contract import MetricDef
from lesson_contract.authoring import format_value

from lab.domain.types import LessonResults, SampleRecord


def clip_badge(text: str, limit: int = 24) -> str:
    flat = " ".join(text.split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


def n_stratum(results: LessonResults, variant: str, stratum: str) -> int:
    return sum(1 for r in results.variants[variant].records if r.stratum == stratum)


def misroute_rate(records: list[SampleRecord]) -> float | None:
    flagged = [
        v
        for r in records
        if r.status == "ok"
        for v in [r.scores.get("misrouted")]
        if isinstance(v, bool)
    ]
    if not flagged:
        return None
    return sum(1 for v in flagged if v) / len(flagged)


def fmt_misroute(results: LessonResults, variant: str) -> str:
    value = results.variants[variant].diagnostics.get("misroute_rate")
    if value is None:
        value = misroute_rate(results.variants[variant].records)
    definition = MetricDef.model_validate(
        {
            "id": "misroute_rate",
            "label": "Misroute rate",
            "description": "Share of tasks whose triage domain set ≠ goal domains.",
            "format": "percent",
            "precision": 0,
            "unit": None,
            "better": "down",
        }
    )
    return format_value(None if value is None else float(value), definition)
