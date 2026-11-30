"""A minimal contract-valid lesson for verification tests."""

from __future__ import annotations

from lesson_contract import Lesson, MetricDef, Provenance
from lesson_contract.authoring import entity, flow, link, measured, scene, step

from lab.domain import metric_defs

METRICS: list[MetricDef] = [metric_defs.success_rate(), metric_defs.latency_p50()]


def _scene() -> object:
    return scene(
        entities=[entity("app", "service", "App", 0, 0), entity("llm", "llm", "LLM", 2, 0)],
        links=[link("app", "llm")],
        flows=[flow("ask", "app", "llm")],
    )


def lesson(
    provenance: Provenance,
    *,
    baseline: dict[str, float | None],
    improved: dict[str, float | None],
    baseline_n: int,
    improved_n: int,
) -> Lesson:
    sc = _scene()
    nothing = {m.id: None for m in METRICS}
    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": "toy-lesson",
            "title": "Toy lesson",
            "summary": "A tiny lesson used by the lab's own tests.",
            "level": "beginner",
            "minutes": 3,
            "layout": {"cols": 3, "rows": 1},
            "metrics": METRICS,
            "goals": [{"text": "See a number move", "step": "baseline"}],
            "steps": [
                step(
                    "baseline",
                    short="Baseline",
                    chapter="problem",
                    title="Baseline",
                    body="The starting point.",
                    scene=sc,  # type: ignore[arg-type]
                    metrics=baseline,
                    measurement=measured("baseline", baseline_n),
                    in_production="Generic production note.",
                ),
                step(
                    "improved",
                    short="Improved",
                    chapter="technique",
                    title="Improved",
                    body="The technique.",
                    scene=sc,  # type: ignore[arg-type]
                    metrics=improved,
                    measurement=measured("improved", improved_n),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap",
                    body="What changed.",
                    scene=sc,  # type: ignore[arg-type]
                    metrics=nothing,
                ),
            ],
            "provenance": provenance,
        },
        context={"today": None},
    )
