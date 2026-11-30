"""Pre-run cost and token estimate (spec §5.8). No network beyond the dataset cache."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from lab.domain.budget import PlannedCalls, estimate_run
from lab.domain.types import BudgetEstimate, PricingTable
from lab.lesson_api import CallEstimate, Variant
from lab.orchestration.deps import Deps, VariantPlan

WARMUP_PROMPT_TOKENS = 16
WARMUP_COMPLETION_TOKENS = 1
SECONDS_PER_CALL = 3.0
EMBEDDING_ROLES = frozenset({"embedder", "reranker"})


def sample_text(sample: Any) -> str:
    if isinstance(sample, BaseModel):
        return sample.model_dump_json()
    return json.dumps(sample, default=str)


def default_estimate(
    variant: Variant[Any, Any, Any], sample: Any, deps: Deps
) -> Sequence[CallEstimate]:
    prompt = deps.counter.count(sample_text(sample)) + 200
    completion = min(
        deps.lab.default_completion_tokens,
        deps.lab.max_completion_tokens or deps.lab.default_completion_tokens,
    )
    per_call = CallEstimate(prompt_tokens=prompt, completion_tokens=completion)
    calls = max(1, round(variant.expected_calls))
    return [per_call] * calls


def chat_aliases(roles: Mapping[str, str]) -> list[str]:
    return sorted({alias for role, alias in roles.items() if role not in EMBEDDING_ROLES})


def plan_calls(
    plans: Sequence[VariantPlan],
    remaining: Mapping[str, Sequence[Any]],
    deps: Deps,
) -> list[PlannedCalls]:
    planned: list[PlannedCalls] = []
    for plan in plans:
        samples = remaining.get(plan.variant.id, [])
        if not samples:
            continue
        totals: dict[str, list[float]] = {}  # model -> [prompt, completion]
        for s in samples:
            estimates = plan.variant.estimate(s) or default_estimate(plan.variant, s, deps)
            for e in estimates:
                model = plan.config.upstreams[plan.config.roles[e.role]]
                bucket = totals.setdefault(model, [0.0, 0.0])
                bucket[0] += e.prompt_tokens
                bucket[1] += e.completion_tokens
        n = len(samples)
        planned += [
            PlannedCalls(plan.variant.id, model, n, p / n, c / n)
            for model, (p, c) in totals.items()
        ]
    if planned and plans:
        config = plans[0].config
        for alias in chat_aliases(config.roles):
            planned.append(
                PlannedCalls(
                    "warmup",
                    config.upstreams[alias],
                    deps.lab.warmup_calls,
                    WARMUP_PROMPT_TOKENS,
                    WARMUP_COMPLETION_TOKENS,
                )
            )
    return planned


def projected_duration_s(
    plans: Sequence[VariantPlan],
    remaining: Mapping[str, Sequence[Any]],
    concurrency: int | None,
    deps: Deps,
) -> float:
    """Rough wall time of a live run, for the surcharge-window warning only."""
    calls = sum(
        len(remaining.get(p.variant.id, ())) * max(1.0, p.variant.expected_calls) for p in plans
    )
    return calls * SECONDS_PER_CALL / max(1, concurrency or deps.lab.concurrency)


def estimate_plans(
    plans: Sequence[VariantPlan],
    remaining: Mapping[str, Sequence[Any]],
    deps: Deps,
    pricing: PricingTable | None = None,
) -> BudgetEstimate:
    return estimate_run(
        plan_calls(plans, remaining, deps), pricing or deps.pricing, deps.lab.safety_factor
    )
