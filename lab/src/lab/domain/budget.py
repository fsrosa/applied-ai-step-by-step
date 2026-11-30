"""Budget estimate, projection and the abort decision (spec §5.8)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from lab.domain.cost import call_cost, price_of
from lab.domain.types import (
    BudgetEstimate,
    BudgetLimits,
    LineEstimate,
    PricingTable,
    SpendEntry,
    Usage,
)


@dataclass(frozen=True)
class PlannedCalls:
    """Expected calls for one estimate line: `samples` x (`prompt_tokens`, `completion_tokens`)
    per sample, all served by `model`."""

    label: str
    model: str
    samples: int
    prompt_tokens_per_sample: float
    completion_tokens_per_sample: float
    cached_prompt_tokens_per_sample: float = 0.0  # part of prompt_tokens_per_sample


@dataclass(frozen=True)
class Proceed:
    pass


type Cap = Literal["run", "total", "tokens"]


@dataclass(frozen=True)
class Abort:
    cap: Cap
    reason: str


type Decision = Proceed | Abort


def _usd(n: float) -> str:
    return f"US$ {n:.2f}"


def estimate_run(
    plan: Sequence[PlannedCalls], pricing: PricingTable, safety_factor: float
) -> BudgetEstimate:
    """Billed-price estimate with the safety factor; `list_total_usd` prices the same tokens at
    the undiscounted list price."""
    by_label: dict[str, list[PlannedCalls]] = {}
    for item in plan:
        by_label.setdefault(item.label, []).append(item)
    lines: list[LineEstimate] = []
    for label, items in by_label.items():
        prompt = completion = 0
        usd = list_usd = 0.0
        for item in items:
            p = math.ceil(item.prompt_tokens_per_sample * item.samples * safety_factor)
            c = math.ceil(item.completion_tokens_per_sample * item.samples * safety_factor)
            cached = min(
                p, math.ceil(item.cached_prompt_tokens_per_sample * item.samples * safety_factor)
            )
            usage = Usage(prompt_tokens=p, completion_tokens=c, cached_prompt_tokens=cached)
            price = price_of(pricing, item.model)
            usd += call_cost(usage, price)
            list_usd += call_cost(usage, price.listed())
            prompt += p
            completion += c
        lines.append(
            LineEstimate(
                label=label,
                samples=max(i.samples for i in items),
                prompt_tokens=prompt,
                completion_tokens=completion,
                usd=usd,
                list_usd=list_usd,
            )
        )
    return BudgetEstimate(
        lines=lines,
        safety_factor=safety_factor,
        total_usd=math.fsum(line.usd for line in lines),
        total_tokens=sum(line.prompt_tokens + line.completion_tokens for line in lines),
        list_total_usd=math.fsum(line.list_usd or 0.0 for line in lines),
    )


def project_spend(done_cost: float, done_n: int, remaining_n: int) -> float:
    """Actual spend plus the mean observed cost per sample for the remaining samples."""
    if done_n <= 0:
        return done_cost
    return done_cost + done_cost / done_n * remaining_n


def ledger_total(entries: Iterable[SpendEntry]) -> float:
    return math.fsum(e.usd for e in entries)


def budget_decision(
    amount: float,
    run_spent: float,
    ledger_total: float,
    limits: BudgetLimits,
    *,
    tokens: int = 0,
    run_tokens: int = 0,
) -> Decision:
    """Abort when spending `amount` more (and `tokens` more) would cross a cap. The total cap
    is checked first: a per-run override can never lift it."""
    left = limits.total_max_usd - ledger_total
    if ledger_total + amount > limits.total_max_usd:
        return Abort(
            "total",
            f"total cap {_usd(limits.total_max_usd)} would be crossed: ledger is at "
            f"{_usd(ledger_total)}, only {_usd(max(left, 0.0))} left, this needs {_usd(amount)}",
        )
    if run_spent + amount > limits.max_usd:
        return Abort(
            "run",
            f"per-run cap {_usd(limits.max_usd)} would be crossed: run has spent "
            f"{_usd(run_spent)}, this needs {_usd(amount)}",
        )
    if run_tokens + tokens > limits.max_tokens:
        return Abort(
            "tokens",
            f"token cap {limits.max_tokens:,} would be crossed: run has used {run_tokens:,}, "
            f"this needs {tokens:,}",
        )
    return Proceed()
