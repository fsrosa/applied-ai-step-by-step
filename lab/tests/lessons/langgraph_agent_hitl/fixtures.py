"""Offline store/tasks and a synthetic LessonResults that satisfies claims C1-C8."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.langgraph_agent_hitl.dataset import (
    RetailTask,
    parse_tasks,
    to_sample,
)
from lab.lessons.langgraph_agent_hitl.metrics import METRICS
from lab.lessons.langgraph_agent_hitl.scoring import expected_store_hash
from lab.lessons.langgraph_agent_hitl.store import StoreSnapshot
from tests.builders import PRICING, call, manifest, sample

FIXTURES = Path(__file__).parents[2] / "fixtures" / "datasets" / "langgraph-agent-hitl"
CTX = AggregationContext(pricing=PRICING)


def snapshot() -> StoreSnapshot:
    return StoreSnapshot(
        users=(FIXTURES / "store_users.json").read_text(encoding="utf-8"),
        orders=(FIXTURES / "store_orders.json").read_text(encoding="utf-8"),
        products=(FIXTURES / "store_products.json").read_text(encoding="utf-8"),
    )


def tasks_source() -> str:
    return (FIXTURES / "tasks_snippet.py").read_text(encoding="utf-8")


def retail_tasks() -> list[RetailTask]:
    snap = snapshot()
    out: list[RetailTask] = []
    for parsed in parse_tasks(tasks_source()):
        digest = expected_store_hash(parsed.actions, snap)
        out.append(to_sample(parsed, digest))
    return out


def cancel_task() -> RetailTask:
    return retail_tasks()[0]


def exchange_task() -> RetailTask:
    return retail_tasks()[2]


def _gen_calls(n: int, prompt: int = 6500) -> list[Any]:
    return [
        call(prompt=prompt, completion=120, latency_ms=800.0, cached=int(prompt * 0.8))
        for _ in range(n)
    ]


def _hitl_record(
    sample_id: str,
    *,
    solved: bool,
    wrong_write: bool,
    interventions: float | None,
    tool_calls: float,
    budget_stop: bool = False,
    stop_reason: str = "final",
    crashed: bool = False,
    dedup_hits: float = 0.0,
    tokens_calls: int = 9,
    prompt: int = 6500,
    wall_ms: float = 12000.0,
    final_reply: str = "Done.",
) -> SampleRecord:
    scores = {
        "solved": solved,
        "wrong_write": wrong_write,
        "interventions": interventions,
        "tool_calls": tool_calls,
        "budget_stop": budget_stop,
        "crashed": crashed,
        "dedup_hits": dedup_hits,
        "tool_errors": 0.0,
        "checkpoint_ms_mean": None,
    }
    return sample(
        sample_id,
        scores=scores,
        calls=_gen_calls(tokens_calls, prompt=prompt),
        wall_ms=wall_ms,
        tool_calls=int(tool_calls),
        stratum="cancel",
    ).model_copy(
        update={
            "output": {
                "final_reply": final_reply,
                "executed_writes": [],
                "tool_calls": tool_calls,
                "interventions": interventions,
                "stop_reason": stop_reason,
                "crashed": crashed,
                "dedup_hits": dedup_hits,
                "store_hash": "abc",
                "tool_errors": 0.0,
            }
        }
    )


def _variant(
    variant_id: str,
    records: list[SampleRecord],
    *,
    diagnostics: dict[str, Any] | None = None,
) -> VariantResult:
    metrics = aggregate_variant(records, METRICS, CTX)
    return VariantResult(
        variant_id=variant_id,
        sample_size=len(records),
        metrics=metrics,
        diagnostics=diagnostics or {"intervals": {}, "ok": len(records), "samples": len(records)},
        records=records,
        manifest=manifest(
            mode="fake",
            lesson_id="langgraph-agent-hitl",
            variant_id=variant_id,
            sample_ids=[r.sample_id for r in records],
        ),
    )


def recorded_results() -> LessonResults:
    """Numbers crafted so claims C1-C8 hold and narrative badges stay short."""
    baseline = [
        _hitl_record(
            f"b{i}",
            solved=i < 5,
            wrong_write=i in {1, 3},
            interventions=None,
            tool_calls=8.0,
            tokens_calls=9,
            prompt=6000,
        )
        for i in range(12)
    ]
    # Restart: more tokens than baseline
    restart = [
        _hitl_record(
            f"r{i}",
            solved=i < 4,
            wrong_write=i in {1, 2},
            interventions=None,
            tool_calls=12.0,
            tokens_calls=14,
            prompt=7000,
            crashed=i < 8,
        )
        for i in range(12)
    ]
    # Resume: fewer tokens than restart, most crashed, some dedup
    resume = [
        _hitl_record(
            f"u{i}",
            solved=i < 5,
            wrong_write=i == 2,
            interventions=None,
            tool_calls=9.0,
            tokens_calls=10,
            prompt=6200,
            crashed=i < 9,
            dedup_hits=1.0 if i < 3 else 0.0,
        )
        for i in range(12)
    ]
    # Approval: zero wrong writes, some interventions
    approval = [
        _hitl_record(
            f"a{i}",
            solved=i < 6,
            wrong_write=False,
            interventions=0.5 if i % 3 == 0 else 0.0,
            tool_calls=9.0,
            tokens_calls=10,
            prompt=6500,
        )
        for i in range(12)
    ]
    # Budget 12
    budget = [
        _hitl_record(
            f"g{i}",
            solved=i < 6,
            wrong_write=False,
            interventions=0.25,
            tool_calls=8.0 if i < 11 else 11.0,
            tokens_calls=9,
            prompt=6400,
            budget_stop=i == 11,
            stop_reason="budget" if i == 11 else "final",
        )
        for i in range(12)
    ]
    # Tight budget: cheaper (fewer calls), more stops
    tight = [
        _hitl_record(
            f"t{i}",
            solved=i < 3,
            wrong_write=False,
            interventions=0.1,
            tool_calls=5.0,
            tokens_calls=5,
            prompt=5000,
            budget_stop=i >= 4,
            stop_reason="budget" if i >= 4 else "final",
        )
        for i in range(12)
    ]

    variants = {
        "graph_baseline": _variant("graph_baseline", baseline),
        "crash_restart": _variant("crash_restart", restart),
        "crash_resume": _variant("crash_resume", resume),
        "hitl_approval": _variant("hitl_approval", approval),
        "hitl_budget": _variant("hitl_budget", budget),
        "hitl_budget_tight": _variant("hitl_budget_tight", tight),
    }
    return LessonResults(
        lesson_id="langgraph-agent-hitl",
        variants=variants,
        metrics=[spec.definition for spec in METRICS],
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="abcdef0",
            models=[ModelRef(role="generator", name="deepseek-v4.1-flash")],
            datasets=[
                DatasetRef(
                    name="τ-bench retail (test tasks)",
                    url="https://github.com/sierra-research/tau-bench",
                    license="MIT",
                    subset="fixture",
                    sample_size=12,
                    revision="59a200c6d575d595120f1cb70fea53cef0632f6b",
                )
            ],
            notes="Synthetic fixture for offline build_lesson tests.",
        ),
    )
