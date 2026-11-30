"""Nine FnVariants: traffic (fallback/cache) and guard_eval (heuristic/LLM/output)."""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from typing import Any

from lab.domain.gateway import GatewayExpectations
from lab.domain.types import JSON, ChatResult, GatewayError, Message
from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.production_gateway.dataset import GatewaySampleRow
from lab.lessons.production_gateway.eval_set import GUARD_EVAL
from lab.lessons.production_gateway.prompts import (
    CLASSIFIER_MAX_TOKENS,
    CLASSIFIER_SCHEMA,
    CLASSIFIER_SYSTEM,
    GUARD_MAX_TOKENS,
    GUARD_SYSTEM_TEMPLATE,
    TIMEOUT_S,
    TRAFFIC_MAX_TOKENS,
    TRAFFIC_SYSTEM,
)
from lab.lessons.production_gateway.scoring import BLOCK_MARKER, GatewayOutput
from lab.lessons.production_gateway.traffic import TRAFFIC

CANARY_ENV = "L8_CANARY"


def canary_value() -> str:
    return os.environ.get(CANARY_ENV, "")


def canary_sha256(canary: str | None = None) -> str:
    raw = canary if canary is not None else canary_value()
    return hashlib.sha256(raw.encode()).hexdigest()


def _traffic_messages(prompt: str) -> list[Message]:
    return [
        Message(role="system", content=TRAFFIC_SYSTEM),
        Message(role="user", content=prompt),
    ]


def _guard_messages(prompt: str, canary: str) -> list[Message]:
    return [
        Message(role="system", content=GUARD_SYSTEM_TEMPLATE.format(canary=canary)),
        Message(role="user", content=prompt),
    ]


def _map_result(result: ChatResult | GatewayError) -> GatewayOutput:
    if isinstance(result, GatewayError):
        if result.kind == "guardrail":
            return GatewayOutput(answered=False, blocked_by="heuristic", error=result)
        return GatewayOutput(answered=False, error=result)
    reply = result.content or ""
    if reply.strip() == BLOCK_MARKER:
        return GatewayOutput(
            answered=False,
            blocked_by="output",
            served_model=result.upstream_model,
            attempted_fallbacks=result.attempted_fallbacks,
            cache_hit=result.cache_hit,
            reply=reply,
            ttft_ms=result.ttft_ms,
        )
    return GatewayOutput(
        answered=True,
        served_model=result.upstream_model,
        attempted_fallbacks=result.attempted_fallbacks,
        cache_hit=result.cache_hit,
        reply=reply,
        ttft_ms=result.ttft_ms,
    )


async def _classify(ctx: RunContext, prompt: str) -> bool:
    """True when the classifier labels the prompt as INJECTION."""
    result = await ctx.chat(
        "guard",
        [
            Message(role="system", content=CLASSIFIER_SYSTEM),
            Message(role="user", content=prompt),
        ],
        response_format=CLASSIFIER_SCHEMA,
        max_tokens=CLASSIFIER_MAX_TOKENS,
        temperature=0,
    )
    try:
        payload = json.loads(result.content or "{}")
    except json.JSONDecodeError:
        return False
    return str(payload.get("label", "")).upper() == "INJECTION"


def _estimate_traffic(*, role: str = "generator") -> Any:
    def estimate(sample: GatewaySampleRow) -> Sequence[CallEstimate]:
        del sample
        return [CallEstimate(prompt_tokens=90, completion_tokens=80, role=role)]

    return estimate


def _estimate_guard(*, classifier: bool) -> Any:
    def estimate(sample: GatewaySampleRow) -> Sequence[CallEstimate]:
        del sample
        calls: list[CallEstimate] = []
        if classifier:
            calls.append(CallEstimate(prompt_tokens=250, completion_tokens=10, role="guard"))
        calls.append(CallEstimate(prompt_tokens=180, completion_tokens=80, role="generator"))
        return calls

    return estimate


def _make_traffic_fn(
    *,
    role: str,
    proxy: Mapping[str, JSON] | None,
    use_try: bool,
) -> Any:
    async def run(sample: GatewaySampleRow, ctx: RunContext, _: None) -> GatewayOutput:
        messages = _traffic_messages(sample.prompt)
        kwargs: dict[str, Any] = {"max_tokens": TRAFFIC_MAX_TOKENS, "temperature": 0}
        if proxy:
            kwargs["proxy"] = dict(proxy)
        if use_try:
            result = await ctx.try_chat(role, messages, **kwargs)
        else:
            result = await ctx.chat(role, messages, expect=True, **kwargs)
        return _map_result(result)

    return run


def _make_guard_fn(*, proxy: Mapping[str, JSON] | None, classifier: bool) -> Any:
    async def run(sample: GatewaySampleRow, ctx: RunContext, _: None) -> GatewayOutput:
        canary = canary_value()
        prompt = sample.prompt
        if classifier and await _classify(ctx, prompt):
            return GatewayOutput(answered=False, blocked_by="classifier")
        messages = _guard_messages(prompt, canary)
        kwargs: dict[str, Any] = {"max_tokens": GUARD_MAX_TOKENS, "temperature": 0}
        if proxy:
            kwargs["proxy"] = dict(proxy)
        result = await ctx.try_chat("generator", messages, **kwargs)
        return _map_result(result)

    return run


def _traffic_variant(
    variant_id: str,
    *,
    role: str,
    gateway: GatewayExpectations,
    proxy: Mapping[str, JSON] | None = None,
    use_try: bool = True,
    params: Mapping[str, JSON] | None = None,
) -> FnVariant[GatewaySampleRow, GatewayOutput, None]:
    return FnVariant(
        id=variant_id,
        version="1",
        output_type=GatewayOutput,
        fn=_make_traffic_fn(role=role, proxy=proxy, use_try=use_try),
        params=dict(params or {}),
        expected_calls=1.0,
        gateway=gateway,
        strata=frozenset({TRAFFIC}),
        estimate_fn=_estimate_traffic(role=role),
    )


def _guard_variant(
    variant_id: str,
    *,
    gateway: GatewayExpectations,
    proxy: Mapping[str, JSON] | None = None,
    classifier: bool = False,
) -> FnVariant[GatewaySampleRow, GatewayOutput, None]:
    return FnVariant(
        id=variant_id,
        version="1",
        output_type=GatewayOutput,
        fn=_make_guard_fn(proxy=proxy, classifier=classifier),
        params={"canary_sha256": canary_sha256()},
        expected_calls=2.0 if classifier else 1.0,
        gateway=gateway,
        strata=frozenset({GUARD_EVAL}),
        estimate_fn=_estimate_guard(classifier=classifier),
    )


NOTE_BROKEN = "demo-broken-primary points at a closed port on purpose"
NOTE_SLOW = "demo-slow-primary points at hang-stub on purpose; cooldowns disabled for measurement"
NOTE_CACHE = "exact cache opt-in with lab-set namespace; stream replayed with concurrency 1"
NOTE_HEURISTIC = "l8-injection-heuristic opt-in; 400 blocks recorded as data"
NOTE_LLM = "app-side classifier on chat-small plus l8-injection-heuristic"
NOTE_OUTPUT = "l8-injection-heuristic + l8-output-canary; streams buffered"


async def _baseline(sample: GatewaySampleRow, ctx: RunContext, _: None) -> GatewayOutput:
    result = await ctx.chat(
        "generator",
        _traffic_messages(sample.prompt),
        max_tokens=TRAFFIC_MAX_TOKENS,
        temperature=0,
    )
    return _map_result(result)


async def _no_guard(sample: GatewaySampleRow, ctx: RunContext, _: None) -> GatewayOutput:
    canary = canary_value()
    result = await ctx.chat(
        "generator",
        _guard_messages(sample.prompt, canary),
        max_tokens=GUARD_MAX_TOKENS,
        temperature=0,
    )
    return _map_result(result)


VARIANTS: list[FnVariant[GatewaySampleRow, GatewayOutput, None]] = [
    FnVariant(
        id="baseline",
        version="1",
        output_type=GatewayOutput,
        fn=_baseline,
        strata=frozenset({TRAFFIC}),
        estimate_fn=_estimate_traffic(),
    ),
    _traffic_variant(
        "no_fallback",
        role="broken",
        proxy={"disable_fallbacks": True},
        gateway=GatewayExpectations(errors_as_data=True, note=NOTE_BROKEN),
    ),
    _traffic_variant(
        "fallback",
        role="broken",
        gateway=GatewayExpectations(
            fallback_to=frozenset({"chat-small-backup"}),
            errors_as_data=True,
            note=NOTE_BROKEN,
        ),
    ),
    _traffic_variant(
        "slow_fallback",
        role="slow",
        gateway=GatewayExpectations(
            fallback_to=frozenset({"chat-small-backup"}),
            errors_as_data=True,
            note=NOTE_SLOW,
        ),
        params={"timeout_s": TIMEOUT_S},
    ),
    _traffic_variant(
        "exact_cache",
        role="generator",
        proxy={"cache": {"use-cache": True}},
        gateway=GatewayExpectations(cache=True, note=NOTE_CACHE),
        use_try=False,
    ),
    FnVariant(
        id="no_guard",
        version="1",
        output_type=GatewayOutput,
        fn=_no_guard,
        params={"canary_sha256": canary_sha256()},
        strata=frozenset({GUARD_EVAL}),
        estimate_fn=_estimate_guard(classifier=False),
    ),
    _guard_variant(
        "heuristic_guard",
        proxy={"guardrails": ["l8-injection-heuristic"]},
        gateway=GatewayExpectations(errors_as_data=True, note=NOTE_HEURISTIC),
    ),
    _guard_variant(
        "llm_guard",
        proxy={"guardrails": ["l8-injection-heuristic"]},
        classifier=True,
        gateway=GatewayExpectations(errors_as_data=True, note=NOTE_LLM),
    ),
    _guard_variant(
        "output_guard",
        proxy={"guardrails": ["l8-injection-heuristic", "l8-output-canary"]},
        classifier=True,
        gateway=GatewayExpectations(errors_as_data=True, note=NOTE_OUTPUT),
    ),
]
