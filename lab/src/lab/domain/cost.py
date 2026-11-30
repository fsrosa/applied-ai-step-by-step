"""Call and request cost from provider usage and the versioned pricing table (spec §5.2)."""

from __future__ import annotations

import math
from collections.abc import Collection, Iterable, Sequence

from lab.domain.types import OVERHEAD_ROLES, CallRecord, Price, PricingTable, SampleRecord, Usage

_MTOK = 1_000_000


class PricingMissingError(LookupError):
    def __init__(self, model: str) -> None:
        self.model = model
        super().__init__(f"no price for upstream model '{model}' in pricing.toml")


def call_cost(usage: Usage, price: Price) -> float:
    """Uncached prompt at the input price, cached prompt at the cached price, completion at the
    output price (reasoning tokens are already part of completion tokens)."""
    cached = min(usage.cached_prompt_tokens, usage.prompt_tokens)
    cached_price = (
        price.cached_input_per_mtok
        if price.cached_input_per_mtok is not None
        else price.input_per_mtok
    )
    return (
        (usage.prompt_tokens - cached) * price.input_per_mtok
        + cached * cached_price
        + usage.completion_tokens * price.output_per_mtok
    ) / _MTOK


def price_of(pricing: PricingTable, model: str) -> Price:
    price = pricing.models.get(model)
    if price is None:
        raise PricingMissingError(model)
    return price


def record_cost(call: CallRecord, pricing: PricingTable) -> float:
    """A gateway cache hit and a failed call kept as data cost nothing."""
    if call.cache_hit or call.error is not None:
        return 0.0
    return call_cost(call.usage, price_of(pricing, call.upstream_model))


def counts_role(role: str, roles: Collection[str] | None) -> bool:
    """`roles=None` means every role except measurement overhead (judge, prepare, warmup)."""
    return role not in OVERHEAD_ROLES if roles is None else role in roles


def request_cost(
    calls: Iterable[CallRecord], pricing: PricingTable, roles: Collection[str] | None = None
) -> float:
    return math.fsum(record_cost(c, pricing) for c in calls if counts_role(c.role, roles))


def cost_per_1k(
    records: Sequence[SampleRecord], pricing: PricingTable, roles: Collection[str] | None = None
) -> float | None:
    ok = [r for r in records if r.status == "ok"]
    if not ok:
        return None
    return math.fsum(request_cost(r.calls, pricing, roles) for r in ok) / len(ok) * 1000


def missing_prices(records: Iterable[SampleRecord], pricing: PricingTable) -> set[str]:
    return {c.upstream_model for r in records for c in r.calls} - set(pricing.models)
