"""Metric value display (spec §5.4). Must match the site's TypeScript formatter byte for byte;
`contract/fixtures/format-vectors.json` is the shared golden set both sides test against."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from lesson_contract.models import MetricDef

NOT_MEASURED = "—"


def format_value(value: float | None, metric: MetricDef) -> str:
    if value is None:
        return NOT_MEASURED
    match metric.format:
        case "percent":
            return f"{_number(value * 100, metric.precision)}%"
        case "duration_ms":
            if value < 1000:
                return f"{_number(value, metric.precision)} ms"
            return f"{_number(value / 1000, 1)} s"
        case "usd":
            return f"${_number(value, metric.precision)}"
        case _:
            number = _number(value, metric.precision)
            return f"{number} {metric.unit}" if metric.unit else number


def _number(value: float, precision: int) -> str:
    """Rounds the exact float64 value half-up (same result as JS `toFixed` for values >= 0),
    then groups thousands with commas."""
    rounded = Decimal(value).quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)
    sign = "-" if rounded < 0 else ""
    whole, _, fraction = f"{abs(rounded):f}".partition(".")
    grouped = f"{int(whole):,}"
    return f"{sign}{grouped}.{fraction}" if fraction else f"{sign}{grouped}"
