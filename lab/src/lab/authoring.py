"""Results-aware authoring helpers for `build_lesson`, on top of `lesson_contract.authoring`.

Names differ from the contract helpers on purpose (the contract has `measured(variant, n)`), so
a narrative module can import both:

    from lesson_contract.authoring import step, scene, entity
    from lab.authoring import measured_step, fmt_metric, example

    step("json-mode", ..., **measured_step(results, "json_mode").as_step_fields())
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from lesson_contract import Measurement
from lesson_contract.authoring import format_value

from lab.domain.types import LessonResults, MeasuredStep, SampleRecord


def measured_step(results: LessonResults, variant_id: str) -> MeasuredStep:
    variant = results.variants[variant_id]
    return MeasuredStep(
        metrics=dict(variant.metrics),
        measurement=Measurement(variant=variant_id, sample_size=variant.sample_size),
        trace_url=variant.trace_url,
    )


def step_fields(results: LessonResults, variant_id: str) -> dict[str, Any]:
    """`metrics`, `measurement` and `trace_url` keyword arguments for `authoring.step`."""
    m = measured_step(results, variant_id)
    return {"metrics": m.metrics, "measurement": m.measurement, "trace_url": m.trace_url}


def unmeasured(results: LessonResults) -> dict[str, None]:
    """All-null metrics for steps without a measurement (problem framing, recap)."""
    first = next(iter(results.variants.values()))
    return dict.fromkeys(first.metrics)


def metric_value(results: LessonResults, variant_id: str, metric_id: str) -> float | None:
    return results.variants[variant_id].metrics[metric_id]


def fmt_metric(results: LessonResults, variant_id: str, metric_id: str) -> str:
    """The value exactly as the site renders it (`lesson_contract.format_value`)."""
    return format_value(metric_value(results, variant_id, metric_id), results.metric(metric_id))


def example(
    results: LessonResults, variant_id: str, where: Callable[[SampleRecord], bool] = lambda r: True
) -> SampleRecord:
    """The first recorded sample (in selection order) matching `where`, for payload previews."""
    for record in results.variants[variant_id].records:
        if where(record):
            return record
    raise LookupError(f"no sample of '{variant_id}' matches the predicate")


def truncate_payload(text: str, limit: int = 120) -> str:
    """Single-line preview that fits `Flow.payload` (max 120 characters)."""
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"
