import pytest

from lab.domain import cost, stats
from lab.domain.cost import PricingMissingError
from lab.domain.types import Price, Usage
from tests.builders import PRICING, call, sample

DEEPSEEK = PRICING.models["deepseek-v4.1-flash"]


class TestPercentiles:
    def test_single_observation_is_every_percentile(self) -> None:
        assert stats.percentile([840.0], 50) == 840.0
        assert stats.percentile([840.0], 95) == 840.0

    def test_median_of_even_count_interpolates_between_the_middle_values(self) -> None:
        assert stats.percentile([100.0, 200.0, 300.0, 400.0], 50) == 250.0

    def test_p95_matches_numpy_linear(self) -> None:
        values = [float(v) for v in range(1, 21)]
        assert stats.percentile(values, 95) == pytest.approx(19.05)

    def test_ties_and_order_do_not_matter(self) -> None:
        assert stats.percentile([5.0, 1.0, 5.0, 3.0], 50) == 4.0

    def test_no_observations_is_not_measured(self) -> None:
        assert stats.percentile([], 50) is None
        assert stats.mean([]) is None


class TestConfidenceIntervals:
    def test_wilson_interval_at_n_100_is_about_ten_points_wide_each_side(self) -> None:
        interval = stats.wilson_interval(50, 100)
        assert interval is not None
        low, high = interval
        assert low == pytest.approx(0.404, abs=1e-3)
        assert high == pytest.approx(0.596, abs=1e-3)

    def test_wilson_interval_stays_within_zero_and_one(self) -> None:
        interval = stats.wilson_interval(0, 5)
        assert interval is not None
        assert interval[0] == 0.0 and interval[1] == pytest.approx(0.4345, abs=1e-3)
        assert stats.wilson_interval(0, 0) is None

    def test_bootstrap_is_deterministic_for_a_seed(self) -> None:
        values = [800.0, 950.0, 1020.0, 1100.0, 1500.0, 900.0]
        first = stats.bootstrap_ci(values, lambda v: stats.percentile(v, 50), seed=3)
        again = stats.bootstrap_ci(values, lambda v: stats.percentile(v, 50), seed=3)
        assert first == again
        assert first is not None and first[0] <= first[1]

    def test_bootstrap_of_nothing_is_none(self) -> None:
        assert stats.bootstrap_ci([], stats.mean, seed=1) is None


class TestCallCost:
    def test_prompt_and_completion_are_priced_per_million_tokens(self) -> None:
        usage = Usage(prompt_tokens=1_000_000, completion_tokens=100_000)
        assert cost.call_cost(usage, DEEPSEEK) == pytest.approx(0.12 + 0.048)

    def test_cached_prompt_tokens_use_the_cached_price(self) -> None:
        usage = Usage(prompt_tokens=1_000_000, cached_prompt_tokens=500_000)
        assert cost.call_cost(usage, DEEPSEEK) == pytest.approx(0.06 + 0.0012)

    def test_reasoning_tokens_are_already_billed_as_completion(self) -> None:
        plain = Usage(prompt_tokens=100, completion_tokens=500)
        reasoning = Usage(prompt_tokens=100, completion_tokens=500, reasoning_tokens=400)
        assert cost.call_cost(plain, DEEPSEEK) == cost.call_cost(reasoning, DEEPSEEK)

    def test_embedding_models_only_have_an_input_price(self) -> None:
        price = Price(input_per_mtok=0.01)
        assert cost.call_cost(Usage(prompt_tokens=2_000_000), price) == pytest.approx(0.02)

    def test_a_model_without_a_price_is_an_error_not_zero(self) -> None:
        record = call(model="kimi-k3.1-pro")
        with pytest.raises(PricingMissingError, match=r"kimi-k3\.1-pro"):
            cost.record_cost(record, PRICING)


class TestCostPer1k:
    def test_judge_calls_are_overhead_not_request_cost(self) -> None:
        records = [
            sample(
                "a",
                calls=[
                    call(prompt=1000, completion=0),
                    call(role="judge", model="gpt-6-luna", prompt=10_000, completion=1000),
                ],
            )
        ]
        assert cost.cost_per_1k(records, PRICING) == pytest.approx(0.12)

    def test_only_ok_samples_count(self) -> None:
        records = [
            sample("a", calls=[call(prompt=1000, completion=0)]),
            sample("b", status="transport_error", calls=[call(prompt=10**6, completion=0)]),
        ]
        assert cost.cost_per_1k(records, PRICING) == pytest.approx(0.12)

    def test_explicit_roles_select_what_counts(self) -> None:
        records = [
            sample(
                "a",
                calls=[
                    call(prompt=1000, completion=0),
                    call(role="embedder", model="bge-m3", kind="embed", prompt=1000, completion=0),
                ],
            )
        ]
        assert cost.cost_per_1k(records, PRICING, roles=("embedder",)) == pytest.approx(0.01)

    def test_no_ok_samples_is_not_measured(self) -> None:
        assert cost.cost_per_1k([sample("a", status="crash")], PRICING) is None
