"""Metric values read the same in lab prose and site chips (spec §5.4, shared golden vectors)."""

from __future__ import annotations

import json
import shutil
import subprocess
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


@pytest.mark.parametrize(
    ("value", "fmt", "precision", "expected"),
    [
        (1150, "duration_ms", 0, "1.2 s"),
        (2650, "duration_ms", 0, "2.7 s"),
        (1.005, "usd", 2, "$1.01"),
        (2.5, "integer", 0, "3"),
        (999.6, "duration_ms", 0, "1.0 s"),
    ],
)
def test_midpoints_round_the_way_a_reader_rounds_the_printed_number(
    value: float, fmt: str, precision: int, expected: str
) -> None:
    metric = MetricDef.model_validate(
        {"id": "m", "label": "m", "description": "m", "format": fmt, "precision": precision,
         "unit": None, "better": "down"}
    )  # fmt: skip
    assert format_value(value, metric) == expected


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_documented_string_algorithm_in_javascript_agrees_with_every_vector() -> None:
    script = CONTRACT_DIR / "scripts" / "format-reference.mjs"
    result = subprocess.run(["node", str(script)], capture_output=True, text=True, check=False)
    report = json.loads(result.stdout)
    assert report == {"cases": len(VECTORS), "mismatches": []}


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
        "latency_p50_ms": "2.7 s",
        "tokens_per_request": "4,900 tokens",
        "cost_per_1k_usd": "$2.12",
        "llm_calls_per_request": "2.40 calls",
    }
