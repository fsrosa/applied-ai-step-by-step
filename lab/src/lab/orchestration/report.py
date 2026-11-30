"""`lab report`: metrics, intervals and warnings from the cache, without writing anything."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lab.domain.diagnostics import overlapping_steps
from lab.domain.issues import LabIssue
from lab.domain.types import LessonResults
from lab.lesson_api import LessonModule
from lab.orchestration.deps import Deps
from lab.orchestration.export import ExportOptions, load_results


@dataclass
class LessonReport:
    lesson_id: str
    results: LessonResults | None
    issues: list[LabIssue] = field(default_factory=list)
    overlaps: list[str] = field(default_factory=list)


def _interval(value: Any) -> tuple[float, float] | None:
    if isinstance(value, list) and len(value) == 2:
        return float(value[0]), float(value[1])
    return None


def lesson_report(lesson: LessonModule[Any, Any, Any], deps: Deps) -> LessonReport:
    """Stale and mixed-commit runs are reported, not refused: this is a read-only view."""
    results, issues = load_results(
        lesson, deps, ExportOptions(allow_stale=True, allow_mixed_commits=True)
    )
    report = LessonReport(lesson.id, results, issues)
    if results is None:
        return report
    intervals: dict[str, dict[str, tuple[float, float] | None]] = {}
    for vid, variant in results.variants.items():
        raw = variant.diagnostics.get("intervals")
        per_metric = raw if isinstance(raw, dict) else {}
        intervals[vid] = {m: _interval(v) for m, v in per_metric.items()}
    order = [v.id for v in lesson.variants if v.id in results.variants]
    report.overlaps = overlapping_steps(order, intervals, [m.id for m in lesson.metrics])
    return report
