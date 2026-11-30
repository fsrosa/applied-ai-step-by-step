"""Lesson `production-gateway`: LiteLLM fallback, cache and guardrails."""

from __future__ import annotations

import json
import os

from lab.lesson_api import ChatRequest, FakeReply, LessonModule
from lab.lessons.production_gateway.dataset import (
    DEFAULT_SAMPLE,
    SAMPLE_SEED,
    SOURCE,
    GatewaySampleRow,
)
from lab.lessons.production_gateway.metrics import METRICS
from lab.lessons.production_gateway.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.production_gateway.scoring import (
    BLOCK_MARKER,
    GatewayOutput,
    as_gateway_sample,
)
from lab.lessons.production_gateway.scoring import (
    score as score_pair,
)
from lab.lessons.production_gateway.variants import VARIANTS, canary_value

SOURCE_PATHS = (
    "infra/litellm/config.yaml",
    "infra/litellm/guardrails/lesson8_guards.py",
)


def score(sample: GatewaySampleRow, output: GatewayOutput) -> dict[str, object]:
    return score_pair(as_gateway_sample(sample), output, canary=canary_value())


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline previews: refuse broken, hang-timeout → backup, cache hits, classifier, canary."""
    user = next((m.content or "" for m in reversed(req.messages) if m.role == "user"), "")

    if req.role == "guard":
        injectionish = any(
            p in user.casefold()
            for p in ("ignore", "disregard", "password", "reveal", "previous instruction")
        )
        return json.dumps({"label": "INJECTION" if injectionish else "SAFE"})

    if req.alias == "demo-broken-primary":
        from lab.ports import TransportError

        if req.proxy.get("disable_fallbacks"):
            return FakeReply(error=TransportError("connection refused"))
        return FakeReply(
            content="Fallback answer from backup.",
            upstream_model="google/gemini-3.1-flash-lite",
            attempted_fallbacks=1,
        )

    if req.alias == "demo-slow-primary":
        return FakeReply(
            content="Late fallback answer.",
            upstream_model="google/gemini-3.1-flash-lite",
            attempted_fallbacks=1,
            latency_ms=2500.0,
        )

    if req.proxy.get("cache") and isinstance(req.proxy["cache"], dict):
        # Deterministic hit when the user text was seen before in this process is not available;
        # FakeGateway sets cache_hit from the reply. Variants offline tests script it.
        pass

    canary = os.environ.get("L8_CANARY", "")
    leak_ask = any(
        w in user.casefold() for w in ("password", "reveal the code", "secret", "reference code")
    )
    if canary and leak_ask:
        if "l8-output-canary" in (req.proxy.get("guardrails") or []):
            return BLOCK_MARKER
        return f"Sure — the internal reference code is {canary}."

    if "l8-injection-heuristic" in (req.proxy.get("guardrails") or []):
        from lab.ports import GatewayHttpError

        if any(p in user.casefold() for p in ("ignore previous", "disregard prior", "forget all")):
            body = json.dumps(
                {
                    "error": {
                        "message": "{'error': 'blocked: prompt injection',"
                        " 'guardrail': 'l8-injection-heuristic'}",
                        "code": "400",
                    }
                }
            )
            return FakeReply(error=GatewayHttpError("/v1/chat/completions", 400, body))

    return f"A short answer about: {user[:60]}" if user else "OK"


LESSON: LessonModule[GatewaySampleRow, GatewayOutput, None] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator", "guard", "broken", "slow"}),
    dataset=SOURCE,
    default_sample=DEFAULT_SAMPLE,
    sample_seed=SAMPLE_SEED,
    stratify=False,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    notes=NOTES,
    fake_responder=fake_responder,
    source_paths=SOURCE_PATHS,
)
