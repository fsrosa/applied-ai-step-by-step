"""Results-aware authoring helpers for `build_lesson`, on top of `lesson_contract.authoring`.

Names differ from the contract helpers on purpose (the contract has `measured(variant, n)`), so
a narrative module can import both:

    from lesson_contract.authoring import step, scene, entity
    from lab.authoring import measured_step, fmt_metric, example

    step("json-mode", ..., **measured_step(results, "json_mode").as_step_fields())
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from lesson_contract import Measurement, MetricDef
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


def fmt_diag(
    results: LessonResults,
    variant_id: str,
    key: str,
    *,
    format: Literal[
        "integer", "decimal", "percent", "duration_ms", "duration_s", "currency_usd", "raw"
    ],
    precision: int = 0,
    unit: str | None = None,
) -> str:
    """Format a diagnostic or a mean score with an ad-hoc `MetricDef`."""
    variant = results.variants[variant_id]
    value: Any
    if key in variant.diagnostics:
        value = variant.diagnostics[key]
    elif key in variant.metrics:
        value = variant.metrics[key]
    else:
        # Mean of a per-sample score.
        scores = [
            float(s)
            for r in variant.records
            if r.status == "ok"
            and (s := r.scores.get(key)) is not None
            and isinstance(s, int | float)
            and not isinstance(s, bool)
        ]
        value = sum(scores) / len(scores) if scores else None
    return format_value(
        value if isinstance(value, int | float) and not isinstance(value, bool) else None,
        MetricDef(
            id=key,
            label=key,
            description=key,
            format=format,
            precision=precision,
            unit=unit,
            better="up",
        ),
    )


def fmt_param(results: LessonResults, variant_id: str, key: str, *, unit: str | None = None) -> str:
    """A value from `RunConfig.variant_params`, for example a 2 s timeout."""
    params = results.variants[variant_id].manifest.config.variant_params
    if key not in params:
        raise KeyError(f"variant '{variant_id}' has no param '{key}'")
    value = params[key]
    text = str(value)
    return f"{text} {unit}" if unit else text


def interval(results: LessonResults, variant_id: str, metric_id: str) -> tuple[float, float] | None:
    raw = results.variants[variant_id].diagnostics.get("intervals", {})
    if not isinstance(raw, dict):
        return None
    bounds = raw.get(metric_id)
    if not isinstance(bounds, list | tuple) or len(bounds) != 2:
        return None
    low, high = bounds
    if not isinstance(low, int | float) or not isinstance(high, int | float):
        return None
    if isinstance(low, bool) or isinstance(high, bool):
        return None
    return float(low), float(high)


def differs(results: LessonResults, metric_id: str, a: str, b: str) -> str:
    """Compare two variants on a metric, naming noise when intervals overlap."""
    va = metric_value(results, a, metric_id)
    vb = metric_value(results, b, metric_id)
    metric = results.metric(metric_id)
    fa = format_value(va, metric)
    fb = format_value(vb, metric)
    ia, ib = interval(results, a, metric_id), interval(results, b, metric_id)
    n = results.variants[b].sample_size
    if ia is not None and ib is not None and not (ia[1] < ib[0] or ib[1] < ia[0]):
        return f"{fa} versus {fb}, inside the noise at n = {n}"
    if va is not None and vb is not None and vb > va:
        return f"rises from {fa} to {fb}"
    if va is not None and vb is not None and vb < va:
        return f"falls from {fa} to {fb}"
    return f"{fa} versus {fb}"


def wilson_halfwidth(results: LessonResults, variant_id: str, metric_id: str) -> str:
    """`±N points` from the Wilson interval half-width, in percentage points."""
    bounds = interval(results, variant_id, metric_id)
    value = metric_value(results, variant_id, metric_id)
    if bounds is None or value is None:
        return "±?"
    half = (bounds[1] - bounds[0]) / 2
    points = round(half * 100)
    return f"±{points} points"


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
