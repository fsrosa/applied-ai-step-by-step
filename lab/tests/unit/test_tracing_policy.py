"""EXT-15: per-variant tracing policy and deterministic sampling."""

from __future__ import annotations

from lab.adapters.langfuse_tracer import NoopSpan, NoopTracer
from lab.domain.tracing import (
    TracingPolicy,
    deterministic_trace_id,
    is_sampled,
    should_trace,
)


def test_tracing_off_creates_no_span_and_no_traceparent() -> None:
    trace_id, traced = should_trace(TracingPolicy(mode="off"), "seed")
    assert trace_id is None and not traced
    with NoopTracer().sample_span(
        lesson="l",
        variant="v",
        run_id="r",
        sample_id="s",
        mode="fake",
        trace_seed="seed",
        metadata={},
        trace_id=None,
        traced=False,
    ) as span:
        assert span.trace_id is None
        assert span.traceparent() is None


def test_sampling_decision_is_deterministic_and_made_before_the_span() -> None:
    policy = TracingPolicy(mode="on", sample_rate=0.25)
    a = should_trace(policy, "cfg:sample-1")
    b = should_trace(policy, "cfg:sample-1")
    assert a == b
    tid, traced = a
    assert tid is not None
    assert traced == is_sampled(tid, 0.25)


def test_unsampled_traceparent_has_flags_00() -> None:
    tid = deterministic_trace_id("cfg:s")
    span = NoopSpan(tid, sampled=False)
    parent = span.traceparent()
    assert parent is not None
    assert parent.endswith("-00")
    assert tid in parent


def test_sampled_share_is_close_to_the_rate_over_10k_ids() -> None:
    rate = 0.25
    hits = sum(1 for i in range(10_000) if is_sampled(deterministic_trace_id(f"id-{i}"), rate))
    share = hits / 10_000
    assert abs(share - rate) < 0.02
