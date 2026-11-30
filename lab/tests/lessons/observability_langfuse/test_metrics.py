"""Metric aggregators: null span p50s, traced/prompt-linked shares, claims."""

from __future__ import annotations

from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.domain.types import SampleRecord
from lab.lessons.observability_langfuse.metrics import METRICS
from lab.lessons.observability_langfuse.narrative import CLAIMS, _cost_deviation
from tests.builders import PRICING
from tests.lessons.observability_langfuse.synthetic import synthetic_results


def _record(
    sample_id: str,
    *,
    traced: bool = True,
    scores: dict | None = None,
    wall_ms: float = 1000.0,
) -> SampleRecord:
    return SampleRecord(
        sample_id=sample_id,
        stratum="card_arrival",
        status="ok",
        scores=scores or {},
        wall_ms=wall_ms,
        traced=traced,
        trace_id=f"tid-{sample_id}" if traced or scores else None,
        calls=[],
    )


def test_span_p50_null_when_no_complete_trace() -> None:
    records = [
        _record("a", traced=False, scores={"trace_complete": False, "lab_llm_calls": 2}),
        _record("b", traced=False, scores={"trace_complete": False, "lab_llm_calls": 2}),
    ]
    metrics = aggregate_variant(records, METRICS, AggregationContext(pricing=PRICING))
    assert metrics["classify_p50_ms"] is None
    assert metrics["draft_p50_ms"] is None
    assert metrics["traced_share"] == 0.0


def test_span_p50_from_complete_traces() -> None:
    records = [
        _record(
            "a",
            scores={
                "trace_complete": True,
                "span_ms_classify": 1800.0,
                "span_ms_draft": 700.0,
                "generations_prompt_linked": 0,
                "lab_llm_calls": 2,
                "intent_correct": True,
            },
        ),
        _record(
            "b",
            scores={
                "trace_complete": True,
                "span_ms_classify": 2000.0,
                "span_ms_draft": 600.0,
                "generations_prompt_linked": 0,
                "lab_llm_calls": 2,
                "intent_correct": True,
            },
        ),
    ]
    metrics = aggregate_variant(records, METRICS, AggregationContext(pricing=PRICING))
    assert metrics["classify_p50_ms"] == 1900.0
    assert metrics["draft_p50_ms"] == 650.0
    assert metrics["traced_share"] == 1.0


def test_prompt_linked_share() -> None:
    records = [
        _record(
            "a",
            scores={
                "trace_complete": True,
                "span_ms_classify": 1000,
                "span_ms_draft": 500,
                "generations_prompt_linked": 2,
                "lab_llm_calls": 2,
            },
        ),
        _record(
            "b",
            traced=False,
            scores={
                "trace_complete": False,
                "generations_prompt_linked": 0,
                "lab_llm_calls": 2,
            },
        ),
    ]
    metrics = aggregate_variant(records, METRICS, AggregationContext(pricing=PRICING))
    assert metrics["prompt_linked_share"] == 0.5


def test_claims_pass_on_synthetic_results() -> None:
    results = synthetic_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_c9_fails_when_costs_diverge() -> None:
    results = synthetic_results()
    bad = results.model_copy(deep=True)
    for r in bad.variants["v2_traced"].records:
        r.scores["trace_cost_usd"] = 0.01
        r.scores["lab_request_cost"] = 0.0002
    c9 = next(c for c in CLAIMS if "cost per trace" in c.description.lower())
    assert not c9.holds(bad)
    assert (_cost_deviation(bad, "v2_traced") or 0) > 0.10
