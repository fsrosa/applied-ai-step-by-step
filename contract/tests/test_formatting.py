"""Metric values read the same in lab prose and site chips (spec §5.4, shared golden vectors)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import CONTRACT_DIR, TODAY

from lesson_contract import Lesson, MetricDef, authoring, format_value

VECTORS: list[dict[str, Any]] = json.loads(
    (CONTRACT_DIR / "fixtures" / "format-vectors.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("vector", VECTORS, ids=[v["case"] for v in VECTORS])
def test_values_format_exactly_like_the_golden_vectors(vector: dict[str, Any]) -> None:
    metric = MetricDef.model_validate(vector["metric"])
    assert format_value(vector["value"], metric) == vector["expected"]


def test_golden_vectors_cover_every_format_and_the_not_measured_case() -> None:
    assert len(VECTORS) >= 25
    formats = {v["metric"]["format"] for v in VECTORS}
    assert formats == {"integer", "decimal", "percent", "duration_ms", "usd"}
    assert any(v["value"] is None for v in VECTORS)
    assert all(set(v) == {"case", "value", "metric", "expected"} for v in VECTORS)


def test_lab_authors_get_the_formatter_from_the_authoring_helpers() -> None:
    assert authoring.format_value is format_value


def test_the_example_lesson_chips_read_as_a_reader_would_expect(fixture_text: str) -> None:
    lesson = Lesson.model_validate_json(fixture_text, context={"today": TODAY})
    by_id = {m.id: m for m in lesson.metrics}
    tool_sprawl = lesson.steps[5].metrics
    chips = {metric_id: format_value(v, by_id[metric_id]) for metric_id, v in tool_sprawl.items()}
    assert chips == {
        "parse_failure_rate": "0.0%",
        "success_rate": "78%",
        "latency_p50_ms": "2.6 s",
        "tokens_per_request": "4,900 tokens",
        "cost_per_1k_usd": "$2.12",
        "llm_calls_per_request": "2.40 calls",
    }
