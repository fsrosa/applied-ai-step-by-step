import pytest

from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.domain.aggregate import AggregationContext, MetricSpec
from tests.builders import PRICING, call, sample

CTX = AggregationContext(pricing=PRICING)


def test_transport_errors_are_excluded_from_every_metric() -> None:
    records = [
        sample("a", wall_ms=1000),
        sample("b", wall_ms=2000),
        sample("c", status="transport_error", wall_ms=60_000),
    ]
    assert agg.latency_p(50)(records, CTX) == 1500


def test_rate_ignores_samples_where_the_score_does_not_apply() -> None:
    records = [
        sample("a", scores={"shortlist_hit": True}),
        sample("b", scores={"shortlist_hit": None}),
        sample("c", scores={"shortlist_hit": False}),
    ]
    assert agg.rate("shortlist_hit")(records, CTX) == 0.5


def test_failure_rate_counts_false_scores() -> None:
    records = [sample(s, scores={"parsed": s != "a"}) for s in "abcd"]
    assert agg.rate("parsed", equals=False)(records, CTX) == 0.25


def test_tokens_per_request_sums_all_generator_calls_of_a_request() -> None:
    records = [
        sample("a", calls=[call(prompt=600, completion=40), call(prompt=700, completion=60)]),
        sample("b", calls=[call(prompt=500, completion=100)]),
    ]
    assert agg.tokens_per_request()(records, CTX) == 1000


def test_a_semantic_retry_counts_as_an_llm_call() -> None:
    records = [sample("a", calls=[call(), call()]), sample("b", calls=[call()])]
    assert agg.llm_calls_per_request()(records, CTX) == 1.5


def test_final_ttft_is_measured_from_the_start_of_the_request() -> None:
    records = [
        sample(
            "a",
            calls=[call(ttft_ms=200, offset_ms=0), call(ttft_ms=250, offset_ms=1200)],
        )
    ]
    assert agg.ttft_p(50, "final")(records, CTX) == 1450
    assert agg.ttft_p(50, "first")(records, CTX) == 200


def test_tool_calls_per_task_is_a_mean() -> None:
    records = [sample("a", tool_calls=2), sample("b", tool_calls=1)]
    assert agg.tool_calls_per_task()(records, CTX) == 1.5


def test_aggregate_variant_rounds_to_six_decimals_and_keeps_spec_order() -> None:
    specs = [
        MetricSpec(metric_defs.success_rate(), agg.rate("correct")),
        MetricSpec(metric_defs.cost_per_1k(), agg.cost_per_1k()),
    ]
    records = [sample(s, scores={"correct": s == "a"}) for s in "abc"]
    out = agg.aggregate_variant(records, specs, CTX)
    assert list(out) == ["success_rate", "cost_per_1k_usd"]
    assert out["success_rate"] == 0.333333
    assert out["cost_per_1k_usd"] == pytest.approx(0.0912)


def test_no_successful_samples_gives_unmeasured_metrics() -> None:
    specs = [MetricSpec(metric_defs.latency_p50(), agg.latency_p(50))]
    assert agg.aggregate_variant([sample("a", status="crash")], specs, CTX) == {
        "latency_p50_ms": None
    }


def test_metric_defs_are_contract_valid_and_overridable() -> None:
    d = metric_defs.success_rate(label="Correct calls")
    assert (d.id, d.format, d.better, d.label) == ("success_rate", "percent", "up", "Correct calls")
    assert metric_defs.recall_at_k(5).id == "recall_at_5"


def test_stage_latency_pooled_vs_per_sample() -> None:
    records = [
        sample("a").model_copy(update={"stages": {"tool": [10.0, 30.0]}}),
        sample("b").model_copy(update={"stages": {"tool": [100.0]}}),
        sample("c").model_copy(update={"stages": {"retrieval": [5.0]}}),
        sample("d", status="crash").model_copy(update={"stages": {"tool": [999.0]}}),
    ]
    assert agg.stage_latency_p("tool", 50)(records, CTX) == 70.0  # sums 40 and 100
    assert agg.stage_latency_p("tool", 50, pooled=True)(records, CTX) == 30.0  # 10, 30, 100
    assert agg.stage_latency_p("rerank", 50)(records, CTX) is None
