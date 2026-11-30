"""Synthetic LessonResults that satisfy claims C1-C9 for narrative tests."""

from __future__ import annotations

import datetime as dt

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.observability_langfuse.metrics import METRICS
from lab.lessons.observability_langfuse.outputs import TriageOutput
from tests.builders import manifest


def _record(
    sample_id: str,
    *,
    traced: bool = True,
    scores: dict | None = None,
    wall_ms: float = 1000.0,
    stratum: str = "card_arrival",
    output: TriageOutput | None = None,
) -> SampleRecord:
    out = output or TriageOutput(
        intent="card_arrival",
        intent_correct=True,
        reply="Thanks for reaching out about your card.",
        reasoning="The customer is waiting on a card delivery.",
        classifier_raw='{"reasoning":"waiting","intent":"card_arrival"}',
        sampled=traced,
        trace_id=f"tid-{sample_id}" if traced else None,
    )
    return SampleRecord(
        sample_id=sample_id,
        stratum=stratum,
        status="ok",
        scores=scores or {},
        wall_ms=wall_ms,
        traced=traced,
        trace_id=f"tid-{sample_id}" if traced or scores else None,
        output=out.model_dump(mode="json"),
        calls=[],
    )


def _variant(vid: str, m: dict[str, float | None], records: list[SampleRecord]) -> VariantResult:
    return VariantResult(
        variant_id=vid,
        metrics=m,
        sample_size=len(records),
        records=records,
        manifest=manifest(lesson_id="observability-langfuse", variant_id=vid),
        diagnostics={"classify_cost_share": 0.7, "classify_completion_tokens": 90},
        trace_url=None,
    )


def _metrics(**kw: float | None) -> dict[str, float | None]:
    base: dict[str, float | None] = {
        "latency_p50_ms": 2000.0,
        "latency_p95_ms": 3500.0,
        "classify_p50_ms": 1800.0,
        "draft_p50_ms": 700.0,
        "cost_per_1k_usd": 0.25,
        "intent_accuracy": 0.85,
        "traced_share": 1.0,
        "prompt_linked_share": 0.0,
    }
    base.update(kw)
    return base


def synthetic_results() -> LessonResults:
    traced_records = [
        _record(
            f"t{i}",
            scores={
                "trace_complete": True,
                "span_ms_classify": 1800,
                "span_ms_draft": 700,
                "generations_prompt_linked": 0,
                "lab_llm_calls": 2,
                "trace_cost_usd": 0.0002,
                "lab_request_cost": 0.0002,
                "intent_correct": True,
            },
            wall_ms=2500,
        )
        for i in range(4)
    ]
    managed_records = [
        _record(
            f"m{i}",
            scores={
                "trace_complete": True,
                "span_ms_classify": 1800,
                "span_ms_draft": 700,
                "generations_prompt_linked": 2,
                "lab_llm_calls": 2,
                "intent_correct": True,
            },
            wall_ms=2500,
        )
        for i in range(4)
    ]
    v1_records = [
        _record(
            f"v{i}",
            scores={
                "trace_complete": True,
                "span_ms_classify": 900,
                "span_ms_draft": 700,
                "generations_prompt_linked": 2,
                "lab_llm_calls": 2,
                "intent_correct": True,
            },
            wall_ms=1600,
        )
        for i in range(4)
    ]
    sampled_records = [
        _record(
            "s0",
            traced=True,
            scores={
                "trace_complete": True,
                "span_ms_classify": 900,
                "span_ms_draft": 700,
                "generations_prompt_linked": 2,
                "lab_llm_calls": 2,
                "orphan_generations": 0,
            },
        ),
        *[
            _record(
                f"s{i}",
                traced=False,
                scores={
                    "trace_complete": False,
                    "generations_prompt_linked": 0,
                    "lab_llm_calls": 2,
                    "orphan_generations": 0,
                },
            )
            for i in range(1, 4)
        ],
    ]
    gateway_records = [
        _record(
            f"g{i}",
            traced=False,
            scores={"trace_complete": False, "generations_prompt_linked": 0, "lab_llm_calls": 2},
            wall_ms=2400,
        )
        for i in range(4)
    ]

    return LessonResults(
        lesson_id="observability-langfuse",
        variants={
            "v2_gateway_only": _variant(
                "v2_gateway_only",
                _metrics(
                    traced_share=0.0,
                    prompt_linked_share=0.0,
                    classify_p50_ms=None,
                    draft_p50_ms=None,
                    latency_p95_ms=3400,
                    cost_per_1k_usd=0.25,
                ),
                gateway_records,
            ),
            "v2_traced": _variant(
                "v2_traced",
                _metrics(traced_share=1.0, prompt_linked_share=0.0, latency_p95_ms=3500),
                traced_records,
            ),
            "v2_managed": _variant(
                "v2_managed",
                _metrics(
                    traced_share=1.0,
                    prompt_linked_share=1.0,
                    classify_p50_ms=1800,
                    cost_per_1k_usd=0.25,
                    latency_p95_ms=3500,
                ),
                managed_records,
            ),
            "v1_managed": _variant(
                "v1_managed",
                _metrics(
                    traced_share=1.0,
                    prompt_linked_share=1.0,
                    classify_p50_ms=900,
                    cost_per_1k_usd=0.19,
                    latency_p95_ms=2200,
                ),
                v1_records,
            ),
            "v1_sampled_25": _variant(
                "v1_sampled_25",
                _metrics(
                    traced_share=0.25,
                    prompt_linked_share=0.25,
                    classify_p50_ms=900,
                    cost_per_1k_usd=0.19,
                    latency_p95_ms=2200,
                ),
                sampled_records,
            ),
        },
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="classifier", name="deepseek-v4.1-flash"),
                ModelRef(role="drafter", name="deepseek-v4.1-flash"),
            ],
            datasets=[
                DatasetRef(
                    name="BANKING77 (Casanueva et al., 2020)",
                    url="https://huggingface.co/datasets/PolyAI/banking77",
                    license="CC-BY-4.0",
                    revision="1846984189f2bc0ac51c6fc3a600fa9e1714e0c6",
                    subset="test split, stratified by intent",
                    sample_size=4,
                )
            ],
            notes="Synthetic fixture.",
        ),
        metrics=[s.definition for s in METRICS],
    )
