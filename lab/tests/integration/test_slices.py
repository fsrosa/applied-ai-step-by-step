"""EXT-6: derived slice results."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from lesson_contract import Lesson

from lab import authoring as la
from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.domain.config import ConfigError
from lab.domain.issues import blocking
from lab.lesson_api import LessonResults, Slice
from lab.orchestration.export import ExportOptions, export_lesson, load_results
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, METRICS, build_lesson

SMALL = Slice(id="json_small", parent="json_mode", strata=frozenset({"small"}))


def _with_slice(build: Any = build_lesson) -> Any:
    return dataclasses.replace(LESSON, slices=[SMALL], build_lesson=build)


async def test_slice_metrics_equal_metrics_over_the_filtered_parent_records(
    tmp_path: Path,
) -> None:
    h = harness.make(tmp_path)
    lesson = _with_slice()
    await run_lesson(lesson, RunOptions(sample=12), h.deps)
    results, issues = load_results(lesson, h.deps, ExportOptions())
    assert results is not None and not blocking(issues)
    parent, sliced = results.variants["json_mode"], results.variants["json_small"]
    records = [r for r in parent.records if r.stratum == "small"]
    assert sliced.records == records and sliced.sample_size == len(records) < parent.sample_size
    ctx = AggregationContext(pricing=h.deps.pricing)
    assert sliced.metrics == aggregate_variant(records, METRICS, ctx)
    assert sliced.manifest == parent.manifest
    assert "json_small is json_mode restricted to small" in (results.provenance.notes or "")


def _build_on_slice(results: LessonResults) -> Lesson:
    lesson = build_lesson(results)
    steps = list(lesson.steps)
    fields = la.step_fields(results, "json_small")
    steps[1] = steps[1].model_copy(update=fields)
    return lesson.model_copy(update={"steps": steps})


async def test_step_measured_on_a_slice_passes_e7(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    lesson = _with_slice(_build_on_slice)
    await run_lesson(lesson, RunOptions(sample=12), h.deps)
    report = export_lesson(lesson, h.deps, h.io)
    assert report.ok, [i.message for i in report.issues]
    assert report.lesson is not None
    assert report.lesson.steps[1].measurement is not None
    assert report.lesson.steps[1].measurement.variant == "json_small"


async def test_slice_makes_no_gateway_calls(tmp_path: Path) -> None:
    plain, sliced = harness.make(tmp_path / "a"), harness.make(tmp_path / "b")
    await run_lesson(LESSON, RunOptions(sample=8), plain.deps)
    await run_lesson(_with_slice(), RunOptions(sample=8), sliced.deps)
    assert len(sliced.gateway.requests) == len(plain.gateway.requests)
    calls = len(sliced.gateway.requests)
    export_lesson(_with_slice(), sliced.deps, sliced.io)
    assert len(sliced.gateway.requests) == calls


@pytest.mark.parametrize(
    ("slices", "message"),
    [
        ([Slice("json_mode", "prompt_only", frozenset({"small"}))], "collides"),
        (
            [SMALL, Slice("tiny", "json_small", frozenset({"small"}))],
            "slices a slice",
        ),
        ([Slice("x", "nope", frozenset({"small"}))], "no variant 'nope'"),
    ],
)
def test_slice_id_colliding_with_a_variant_is_rejected(slices: list[Slice], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        dataclasses.replace(LESSON, slices=slices)
