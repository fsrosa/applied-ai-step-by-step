import datetime as dt

import pytest

from lab.domain.budget import (
    Abort,
    PlannedCalls,
    Proceed,
    budget_decision,
    estimate_run,
    ledger_total,
    project_spend,
)
from lab.domain.types import BudgetLimits, SpendEntry
from tests.builders import PRICING

LIMITS = BudgetLimits(max_usd=0.50, total_max_usd=5.00, max_tokens=5_000_000)


class TestDecision:
    def test_within_both_caps_proceeds(self) -> None:
        assert budget_decision(0.26, 0.0, 1.20, LIMITS) == Proceed()

    def test_estimate_above_the_per_run_cap_is_refused_naming_the_run_cap(self) -> None:
        decision = budget_decision(1.40, 0.0, 0.0, LIMITS)
        assert isinstance(decision, Abort) and decision.cap == "run"
        assert "US$ 0.50" in decision.reason

    def test_total_cap_holds_when_the_per_run_cap_is_raised(self) -> None:
        raised = LIMITS.model_copy(update={"max_usd": 1.00})
        decision = budget_decision(0.45, 0.0, 4.80, raised)
        assert isinstance(decision, Abort) and decision.cap == "total"
        assert "only US$ 0.20 left" in decision.reason

    def test_mid_run_spend_counts_against_the_run_cap(self) -> None:
        decision = budget_decision(0.02, 0.49, 0.0, LIMITS)
        assert isinstance(decision, Abort) and decision.cap == "run"

    def test_token_cap_applies_to_free_models(self) -> None:
        decision = budget_decision(0.0, 0.0, 0.0, LIMITS, tokens=1_000, run_tokens=4_999_500)
        assert isinstance(decision, Abort) and decision.cap == "tokens"

    def test_exactly_reaching_a_cap_is_allowed(self) -> None:
        assert budget_decision(0.25, 0.25, 0.0, LIMITS) == Proceed()


class TestEstimate:
    def test_lesson_one_at_n_100_fits_the_per_lesson_cap(self) -> None:
        # ~11k tokens per sample across 7 variants, ~90% input (spec §9 budget sanity).
        plan = [
            PlannedCalls("all-variants", "deepseek-v4.1-flash", 100, 10_000, 1_000),
        ]
        estimate = estimate_run(plan, PRICING, safety_factor=1.5)
        assert estimate.total_usd == pytest.approx(0.252, abs=1e-3)
        assert estimate.list_total_usd == pytest.approx(0.63, abs=1e-3)
        assert estimate.total_tokens == 1_650_000

    def test_lines_are_grouped_per_variant(self) -> None:
        plan = [
            PlannedCalls("json_mode", "deepseek-v4.1-flash", 10, 600, 40),
            PlannedCalls("tool_shortlist_6", "deepseek-v4.1-flash", 10, 1500, 40),
            PlannedCalls("tool_shortlist_6", "bge-m3", 10, 30, 0),
        ]
        estimate = estimate_run(plan, PRICING, safety_factor=1.0)
        assert [line.label for line in estimate.lines] == ["json_mode", "tool_shortlist_6"]
        assert estimate.lines[1].prompt_tokens == 15_300

    def test_no_remaining_samples_costs_nothing(self) -> None:
        plan = [PlannedCalls("json_mode", "deepseek-v4.1-flash", 0, 600, 40)]
        assert estimate_run(plan, PRICING, 1.5).total_usd == 0


def test_projection_extrapolates_mean_observed_cost() -> None:
    assert project_spend(0.01, 5, 95) == pytest.approx(0.20)
    assert project_spend(0.0, 0, 100) == 0.0


def test_ledger_total_sums_every_entry() -> None:
    entries = [
        SpendEntry(
            ts=dt.datetime(2026, 11, 30, tzinfo=dt.UTC),
            lesson="structured-outputs-tool-calling",
            kind=kind,
            mode="live",
            usd=usd,
            prompt_tokens=1,
            completion_tokens=1,
            pricing_version="2026-11-30",
        )
        for kind, usd in [("run", 1.10), ("warmup", 0.05), ("doctor", 0.05)]
    ]
    assert ledger_total(entries) == pytest.approx(1.20)
