"""build_lesson validates and claims hold on recorded-shaped results."""

from __future__ import annotations

from lesson_contract import Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.multi_agent_supervisor_mcp.metrics import METRICS
from lab.lessons.multi_agent_supervisor_mcp.narrative import CLAIMS, LESSON_ID, build_lesson
from tests.builders import manifest


def _record(sample_id: str, stratum: str, scores: dict, *, tool_ms: list[float]) -> SampleRecord:
    return SampleRecord.model_validate(
        {
            "sample_id": sample_id,
            "stratum": stratum,
            "status": "ok",
            "output": {"reply": f"reply for {sample_id}", "trace": [], "handoffs": []},
            "scores": scores,
            "calls": [
                {
                    "kind": "chat",
                    "role": "generator",
                    "alias": "chat-small",
                    "upstream_model": "deepseek-v4.1-flash",
                    "usage": {
                        "prompt_tokens": 1000,
                        "completion_tokens": 50,
                        "cached_prompt_tokens": 750,
                    },
                    "latency_ms": 100,
                }
            ],
            "tool_calls": int(scores.get("tool_calls", 0)),
            "wall_ms": 500,
            "stages": {"tool": tool_ms},
        }
    )


def _variant(
    variant_id: str,
    metrics: dict[str, float | None],
    records: list[SampleRecord],
    *,
    diagnostics: dict | None = None,
) -> VariantResult:
    return VariantResult(
        variant_id=variant_id,
        sample_size=len(records),
        metrics=metrics,
        diagnostics=diagnostics
        or {
            "intervals": {
                k: [float(v) * 0.8, float(v) * 1.2] if isinstance(v, int | float) else None
                for k, v in metrics.items()
            },
            "misroute_rate": 0.05,
        },
        manifest=manifest(
            mode="fake",
            lesson_id=LESSON_ID,
            variant_id=variant_id,
            sample_ids=[r.sample_id for r in records],
        ),
        records=records,
    )


def _results() -> LessonResults:
    base_scores = {
        "solved": True,
        "domains_ok_share": 1.0,
        "tool_calls": 4.0,
        "handoffs": 0.0,
        "misrouted": None,
        "budget_hit": False,
    }
    one = [_record(f"one{i}", "one_domain", base_scores, tool_ms=[0.2, 0.3]) for i in range(2)]
    two = [
        _record(f"two{i}", "two_domain", {**base_scores, "tool_calls": 6.0}, tool_ms=[0.2, 0.3])
        for i in range(2)
    ]
    all_recs = one + two

    def metrics(
        success: float,
        llm: float,
        tools: float,
        handoffs: float,
        tokens: float,
        latency: float,
        tool_ms: float,
        cost: float,
    ) -> dict[str, float | None]:
        return {
            "success_rate": success,
            "llm_calls_per_request": llm,
            "tool_calls_per_task": tools,
            "handoffs_per_task": handoffs,
            "tokens_per_request": tokens,
            "latency_p50_ms": latency,
            "tool_ms_p50": tool_ms,
            "cost_per_1k_usd": cost,
        }

    variants = {
        "single_inproc": _variant(
            "single_inproc",
            metrics(0.5, 7.0, 5.0, 0.0, 20000, 800, 0.2, 1.3),
            [_record(r.sample_id, r.stratum, base_scores, tool_ms=[0.05]) for r in all_recs],
        ),
        "single_mcp": _variant(
            "single_mcp", metrics(0.5, 7.0, 5.0, 0.0, 20000, 850, 2.0, 1.3), all_recs
        ),
        "supervisor": _variant(
            "supervisor",
            metrics(0.45, 11.0, 5.0, 1.8, 28000, 1400, 2.0, 2.1),
            [
                _record(f"s{i}", "one_domain", {**base_scores, "handoffs": 1.0}, tool_ms=[2.0])
                for i in range(2)
            ]
            + [
                _record(f"s{i}", "two_domain", {**base_scores, "handoffs": 2.0}, tool_ms=[2.0])
                for i in range(2, 4)
            ],
        ),
        "routed": _variant(
            "routed",
            metrics(0.48, 8.0, 5.0, 1.0, 22000, 1000, 2.0, 1.6),
            [
                _record(
                    f"r{i}",
                    "one_domain",
                    {**base_scores, "handoffs": 1.0, "misrouted": False},
                    tool_ms=[2.0],
                )
                for i in range(2)
            ]
            + [
                _record(
                    f"r{i}",
                    "two_domain",
                    {**base_scores, "handoffs": 2.0, "misrouted": False},
                    tool_ms=[2.0],
                )
                for i in range(2, 4)
            ],
            diagnostics={
                "intervals": {
                    "success_rate": [0.2, 0.7],
                    "cost_per_1k_usd": [1.4, 1.8],
                    "llm_calls_per_request": [6.0, 10.0],
                    "tokens_per_request": [18000, 26000],
                    "handoffs_per_task": [0.5, 1.5],
                    "tool_ms_p50": [1.5, 2.5],
                    "latency_p50_ms": [800, 1200],
                    "tool_calls_per_task": [4.0, 6.0],
                },
                "misroute_rate": 0.05,
            },
        ),
        "single_mcp_one": _variant(
            "single_mcp_one", metrics(0.7, 5.0, 3.0, 0.0, 12000, 600, 2.0, 0.9), one
        ),
        "supervisor_one": _variant(
            "supervisor_one",
            metrics(0.65, 8.0, 3.0, 1.0, 16000, 900, 2.0, 1.4),
            [
                _record(f"so{i}", "one_domain", {**base_scores, "handoffs": 1.0}, tool_ms=[2.0])
                for i in range(2)
            ],
        ),
        "single_mcp_multi": _variant(
            "single_mcp_multi", metrics(0.4, 9.0, 6.0, 0.0, 25000, 1000, 2.0, 1.7), two
        ),
        "supervisor_multi": _variant(
            "supervisor_multi",
            metrics(0.4, 13.0, 6.0, 2.0, 32000, 1600, 2.0, 2.5),
            [
                _record(f"sm{i}", "two_domain", {**base_scores, "handoffs": 2.0}, tool_ms=[2.0])
                for i in range(2)
            ],
        ),
        "routed_one": _variant(
            "routed_one",
            metrics(0.7, 6.0, 3.0, 0.5, 14000, 700, 2.0, 1.0),
            [
                _record(f"ro{i}", "one_domain", {**base_scores, "handoffs": 0.5}, tool_ms=[2.0])
                for i in range(2)
            ],
        ),
        "routed_multi": _variant(
            "routed_multi",
            metrics(0.4, 10.0, 6.0, 2.0, 26000, 1200, 2.0, 2.0),
            [
                _record(f"rm{i}", "two_domain", {**base_scores, "handoffs": 2.0}, tool_ms=[2.0])
                for i in range(2)
            ],
        ),
    }
    return LessonResults(
        lesson_id=LESSON_ID,
        variants=variants,
        provenance=Provenance.model_validate(
            {
                "placeholder": True,
                "run_date": "2026-11-30",
                "lab_commit": "a" * 40,
                "models": [{"role": "generator", "name": "deepseek-v4.1-flash"}],
                "datasets": [
                    {
                        "name": "MultiWOZ 2.1 (test goals)",
                        "url": "https://github.com/budzianowski/multiwoz",
                        "license": "MIT",
                        "revision": "fe0c8e65cfcd8462bd33c86e35f21addc84ca82b",
                        "sample_size": 4,
                    }
                ],
                "notes": "fixture results",
            }
        ),
        metrics=[m.definition for m in METRICS],
    )


def test_build_lesson_and_claims() -> None:
    results = _results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description
    lesson = build_lesson(results)
    assert lesson.id == LESSON_ID
    assert len(lesson.steps) == 7
    assert lesson.steps[0].chapter == "problem"
    assert lesson.steps[-1].chapter == "recap"
    for step in lesson.steps:
        for ent in step.scene.entities:
            for b in ent.badges:
                assert len(b.text) <= 24
    assert lesson.steps[1].metrics["tool_ms_p50"] == 2.0
