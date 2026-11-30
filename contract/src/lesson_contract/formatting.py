"""Metric value display (spec §5.4). Must match the site's TypeScript formatter byte for byte;
`contract/fixtures/format-vectors.json` is the shared golden set both sides test against."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from lesson_contract.models import MetricDef

NOT_MEASURED = "—"


def format_value(value: float | None, metric: MetricDef) -> str:
    if value is None:
        return NOT_MEASURED
    exact = _shortest_decimal(value)
    match metric.format:
        case "percent":
            return f"{_grouped(_round(exact.scaleb(2), metric.precision))}%"
        case "duration_ms":
            ms = _round(exact, metric.precision)
            if ms < 1000:
                return f"{_grouped(ms)} ms"
            return f"{_grouped(_round(exact.scaleb(-3), 1))} s"
        case "usd":
            return f"${_grouped(_round(exact, metric.precision))}"
        case _:
            number = _grouped(_round(exact, metric.precision))
            return f"{number} {metric.unit}" if metric.unit else number


def _shortest_decimal(value: float) -> Decimal:
    """The shortest decimal that round-trips to the same float64 (Python `repr`, JS `String`)."""
    return Decimal(repr(float(value)))


def _round(value: Decimal, precision: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)


def _grouped(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    whole, _, fraction = f"{abs(value):f}".partition(".")
    grouped = f"{int(whole):,}"
    return f"{sign}{grouped}.{fraction}" if fraction else f"{sign}{grouped}"
