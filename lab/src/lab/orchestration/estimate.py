"""Pre-run cost and token estimate (spec §5.8). No network beyond the dataset cache."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from lab.domain.aggregate import ok_records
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


def _per_model(
    label: str, n: int, estimates: Sequence[CallEstimate], plan: VariantPlan
) -> list[PlannedCalls]:
    totals: dict[str, list[float]] = {}  # model -> [prompt, completion, cached prompt]
    for e in estimates:
        model = plan.config.upstreams[plan.config.roles[e.role]]
        bucket = totals.setdefault(model, [0.0, 0.0, 0.0])
        bucket[0] += e.prompt_tokens
        bucket[1] += e.completion_tokens
        bucket[2] += e.cached_prompt_tokens
    return [
        PlannedCalls(label, model, n, p / n, c / n, cached / n)
        for model, (p, c, cached) in totals.items()
    ]


def variant_estimates(plan: VariantPlan, samples: Sequence[Any], deps: Deps) -> list[CallEstimate]:
    return [
        e
        for s in samples
        for e in (plan.variant.estimate(s) or default_estimate(plan.variant, s, deps))
    ]


def plan_calls(
    plans: Sequence[VariantPlan],
    remaining: Mapping[str, Sequence[Any]],
    deps: Deps,
    prepare: Sequence[CallEstimate] = (),
) -> list[PlannedCalls]:
    planned: list[PlannedCalls] = []
    for plan in plans:
        samples = remaining.get(plan.variant.id, [])
        if samples:
            estimates = variant_estimates(plan, samples, deps)
            planned += _per_model(plan.variant.id, len(samples), estimates, plan)
    if planned and prepare:
        planned += _per_model("prepare", 1, prepare, plans[0])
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
    prepare: Sequence[CallEstimate] = (),
) -> BudgetEstimate:
    return estimate_run(
        plan_calls(plans, remaining, deps, prepare),
        pricing or deps.pricing,
        deps.lab.safety_factor,
    )


def measured_cache_share(lesson_id: str, variant_id: str, deps: Deps) -> float | None:
    """Cached share of chat prompt tokens in the most recent run of the variant (any config)."""
    latest: tuple[Any, float] | None = None
    for key in deps.store.run_keys(lesson_id):
        if key.variant_id != variant_id:
            continue
        stored = deps.store.load(key)
        if stored is None:
            continue
        chat = [c for r in ok_records(stored[1]) for c in r.calls if c.kind == "chat"]
        prompt = sum(c.usage.prompt_tokens for c in chat)
        if prompt and (latest is None or stored[0].started_at > latest[0]):
            latest = (
                stored[0].started_at,
                sum(c.usage.cached_prompt_tokens for c in chat) / prompt,
            )
    return latest[1] if latest else None


def cache_share_warnings(
    lesson_id: str,
    plans: Sequence[VariantPlan],
    remaining: Mapping[str, Sequence[Any]],
    deps: Deps,
) -> list[str]:
    """A lesson may assume prefix caching only up to the share a probe run measured."""
    warnings: list[str] = []
    for plan in plans:
        samples = remaining.get(plan.variant.id, [])
        chat = [e for e in variant_estimates(plan, samples, deps) if e.role not in EMBEDDING_ROLES]
        prompt = sum(e.prompt_tokens for e in chat)
        if not prompt:
            continue
        assumed = sum(e.cached_prompt_tokens for e in chat) / prompt
        if assumed == 0:
            continue
        measured = measured_cache_share(lesson_id, plan.variant.id, deps)
        if measured is None:
            warnings.append(
                f"{plan.variant.id}: the estimate assumes {assumed:.0%} cached prompt tokens,"
                " not measured yet (run a probe with --sample 5 first)"
            )
        elif assumed > measured + 0.005:
            warnings.append(
                f"{plan.variant.id}: the estimate assumes {assumed:.0%} cached prompt tokens;"
                f" the last run measured {measured:.0%}"
            )
    return warnings
