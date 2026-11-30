"""summarize_trace on recorded Langfuse observation fixtures."""

from __future__ import annotations

from lab.lessons.observability_langfuse.trace_shape import summarize_trace
from tests.lessons.observability_langfuse.fixtures import load_trace


def test_complete_trace() -> None:
    summary = summarize_trace(load_trace("trace_complete.json"), traced=True)
    assert summary.complete
    assert summary.span_ms["classify"] == 1800.0
    assert summary.span_ms["draft"] == 690.0
    assert summary.generations_with_usage == 2
    assert summary.generations_prompt_linked == 0
    assert abs((summary.trace_cost_usd or 0) - 0.00023) < 1e-9


def test_incomplete_missing_draft() -> None:
    summary = summarize_trace(load_trace("trace_incomplete_missing_draft.json"), traced=True)
    assert not summary.complete
    assert "draft" not in summary.span_ms
    assert "classify" in summary.span_ms


def test_standalone_generations_incomplete() -> None:
    summary = summarize_trace(load_trace("trace_standalone_generations.json"), traced=False)
    assert not summary.complete
    assert summary.span_ms == {}
    assert summary.generations == 2
    assert summary.orphan_generations == 2


def test_prompt_linked_generations() -> None:
    summary = summarize_trace(load_trace("trace_prompt_linked.json"), traced=True)
    assert summary.complete
    assert summary.generations_prompt_linked == 2
    assert abs((summary.trace_cost_usd or 0) - 0.00023) < 1e-9


def test_orphan_when_unsampled() -> None:
    summary = summarize_trace(load_trace("trace_standalone_generations.json"), traced=False)
    assert summary.orphan_generations == 2
    summary_traced = summarize_trace(load_trace("trace_complete.json"), traced=True)
    assert summary_traced.orphan_generations == 0
