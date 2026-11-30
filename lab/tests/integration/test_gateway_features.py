"""EXT-2 proxy params, EXT-3 gateway expectations, EXT-4 gateway errors as data (lesson 8)."""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
import respx
from pydantic import BaseModel, ValidationError

from lab.adapters.clock import VirtualClock
from lab.adapters.litellm_gateway import GatewayRequestError, LiteLLMGateway
from lab.domain.config import (
    AliasConfig,
    ConfigError,
    GatewayDemoConfig,
    LabConfig,
    ModelsConfig,
)
from lab.domain.gateway import classify_gateway_error
from lab.domain.hashing import request_hash
from lab.domain.types import ChatRequest, FakeReply, GatewayError, Message
from lab.lesson_api import FnVariant, GatewayExpectations, LessonModule
from lab.orchestration.context import RunContext
from lab.orchestration.export import ExportOptions, load_results
from lab.orchestration.runner import RunOptions, run_lesson
from lab.ports import GatewayHttpError, TransportError
from tests import harness
from tests.toy_lesson import LESSON, Question

BASE = "http://gateway.test"
GUARD_BODY = json.dumps(
    {
        "error": {
            "message": "{'error': 'blocked: prompt injection', 'guardrail': "
            "'l8-injection-heuristic'}",
            "code": "400",
        }
    }
)


class Out(BaseModel):
    answered: bool
    error: GatewayError | None = None
    served: str | None = None


type Fn = Callable[[Question, RunContext, None], Awaitable[Out]]


def _ask(q: Question) -> list[Message]:
    return [Message(role="user", content=f"What is {q.a} * {q.b}?")]


def _harness(tmp_path: Path, responder: Any = None, **kw: Any) -> harness.Harness:
    h = harness.make(tmp_path, responder=responder, **kw)
    m = h.deps.models
    h.deps.models = m.model_copy(
        update={
            "roles": m.roles | {"broken": "demo-broken-primary", "guard": "chat-small"},
            "aliases": m.aliases
            | {"demo-broken-primary": AliasConfig(expected_upstream="deepseek-v4.1-flash")},
            "gateway_demo": GatewayDemoConfig(aliases=["demo-broken-primary"]),
        }
    )
    h.gateway.upstreams = {**h.gateway.upstreams, "demo-broken-primary": "deepseek-v4.1-flash"}
    return h


def _lesson(fn: Fn, gateway: GatewayExpectations, roles: frozenset[str] = frozenset()) -> Any:
    variant = FnVariant(id="v", version="1", output_type=Out, fn=fn, gateway=gateway)
    base = cast("LessonModule[Question, Any, None]", LESSON)
    return dataclasses.replace(
        base,
        roles=LESSON.roles | {"broken"} | roles,
        variants=[variant],
        claims=[],
        score=lambda _q, out: {"parsed": out.answered, "correct": out.answered},
    )


def _records(h: harness.Harness) -> list[Any]:
    stored = h.store.load(h.store.run_keys(LESSON.id)[0])
    assert stored is not None
    return stored[1]


# --- EXT-2 ------------------------------------------------------------------------------


@respx.mock
async def test_proxy_params_are_sent_at_the_top_level_and_extras_inside_extra_body() -> None:
    sse = (
        'data: {"model":"m","choices":[{"index":0,"delta":{"content":"hi"}}]}\n\n'
        'data: {"model":"m","choices":[],"usage":{"prompt_tokens":3,"completion_tokens":1}}\n\n'
        "data: [DONE]\n\n"
    )
    route = respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            content=sse.encode(),
            headers={
                "content-type": "text/event-stream",
                "x-litellm-attempted-fallbacks": "1",
                "x-litellm-model-id": "dep-42",
            },
        )
    )
    gw = LiteLLMGateway(base_url=BASE, api_key="k", clock=VirtualClock(), timeout_s=5)
    req = ChatRequest(
        role="generator",
        alias="chat-resilient",
        messages=(Message(role="user", content="hi"),),
        extra={"top_k": 20},
        proxy={"cache": {"use-cache": True}, "guardrails": ["l8-injection-heuristic"]},
    )
    result = await gw.complete(req)
    body = json.loads(route.calls.last.request.content)
    assert body["cache"] == {"use-cache": True}
    assert body["guardrails"] == ["l8-injection-heuristic"]
    assert body["extra_body"] == {"top_k": 20}
    assert (result.attempted_fallbacks, result.deployment_id) == (1, "dep-42")


def test_unknown_proxy_key_is_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown proxy key"):
        ChatRequest(role="g", alias="a", messages=(), proxy={"fallbacks": []})


def test_proxy_params_change_the_request_hash() -> None:
    plain = ChatRequest(role="g", alias="a", messages=(Message(role="user", content="x"),))
    cached = plain.model_copy(update={"proxy": {"cache": {"use-cache": True}}})
    assert request_hash(plain) != request_hash(cached)
    assert request_hash(plain) == request_hash(plain.model_copy(update={"expect": True}))


def test_gateway_demo_alias_must_be_configured() -> None:
    with pytest.raises(ValidationError, match="demo-typo"):
        ModelsConfig(roles={}, aliases={}, gateway_demo=GatewayDemoConfig(aliases=["demo-typo"]))


# --- EXT-3 ------------------------------------------------------------------------------


async def test_cache_hit_is_priced_at_zero(tmp_path: Path) -> None:
    def hit(req: ChatRequest) -> FakeReply:
        return FakeReply(content="ok", cache_hit=req.alias == "demo-broken-primary")

    h = _harness(tmp_path, hit, mode="live")

    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        r = await ctx.chat("broken", _ask(q), proxy={"cache": {"use-cache": True}}, expect=True)
        return Out(answered=True, served=r.upstream_model)

    lesson = _lesson(fn, GatewayExpectations(cache=True, note="cache demo"))
    summary = await run_lesson(lesson, RunOptions(sample=3), h.deps)
    [plan_hash] = [v.config_hash for v in summary.variants]
    sent = [r for r in h.gateway.requests if r.role == "broken"]
    assert {json.dumps(r.proxy["cache"], sort_keys=True) for r in sent} == {
        json.dumps({"namespace": f"lab-{plan_hash}", "use-cache": True}, sort_keys=True)
    }
    assert sum(e.usd for e in h.ledger.entries() if e.kind == "run") == 0.0
    results, issues = load_results(lesson, h.deps, ExportOptions())
    assert results is not None and not [i for i in issues if i.blocking]
    assert results.variants["v"].metrics["cost_per_1k_usd"] == 0.0


async def test_variant_supplied_cache_namespace_is_a_config_error(tmp_path: Path) -> None:
    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        await ctx.chat("broken", _ask(q), proxy={"cache": {"namespace": "mine"}}, expect=True)
        return Out(answered=True)

    with pytest.raises(ConfigError, match="namespace is set by the lab"):
        await run_lesson(
            _lesson(fn, GatewayExpectations(cache=True)),
            RunOptions(sample=1),
            _harness(tmp_path).deps,
        )


async def test_fallback_answer_is_priced_at_the_served_model(tmp_path: Path) -> None:
    def fallback(req: ChatRequest) -> FakeReply:
        if req.alias != "demo-broken-primary":
            return FakeReply(content="ok")
        return FakeReply(content="ok", upstream_model="gpt-6-luna", attempted_fallbacks=1)

    h = _harness(tmp_path, fallback, mode="live", lab=LabConfig(warmup_calls=0))
    h.deps.models = h.deps.models.model_copy(
        update={
            "aliases": h.deps.models.aliases
            | {"judge": AliasConfig(expected_upstream="gpt-6-luna")}
        }
    )

    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        r = await ctx.chat("broken", _ask(q), expect=True)
        return Out(answered=True, served=r.upstream_model)

    lesson = _lesson(fn, GatewayExpectations(fallback_to=frozenset({"judge"})))
    await run_lesson(lesson, RunOptions(sample=2), h.deps)
    [call] = _records(h)[0].calls
    assert call.upstream_model == "gpt-6-luna" and call.covered and call.attempted_fallbacks == 1
    luna = h.deps.pricing.models["gpt-6-luna"]
    expected = (
        call.usage.prompt_tokens * luna.input_per_mtok
        + call.usage.completion_tokens * luna.output_per_mtok
    ) / 1e6
    run_usd = sum(e.usd for e in h.ledger.entries() if e.kind == "run")
    assert run_usd == pytest.approx(expected * 2, rel=0.01)
    results, issues = load_results(lesson, h.deps, ExportOptions())
    assert results is not None and not [i for i in issues if i.blocking]


async def test_covered_call_to_a_non_demo_alias_is_a_config_error(tmp_path: Path) -> None:
    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        await ctx.chat("generator", _ask(q), expect=True)
        return Out(answered=True)

    with pytest.raises(ConfigError, match="covered call"):
        await run_lesson(
            _lesson(fn, GatewayExpectations(cache=True)),
            RunOptions(sample=1),
            _harness(tmp_path).deps,
        )


async def test_expectation_notes_are_appended_to_provenance(tmp_path: Path) -> None:
    h = _harness(tmp_path, mode="live")

    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        await ctx.chat("broken", _ask(q), expect=True)
        return Out(answered=True)

    lesson = _lesson(fn, GatewayExpectations(cache=True, note="primary is broken on purpose"))
    await run_lesson(lesson, RunOptions(sample=2), h.deps)
    results, _ = load_results(lesson, h.deps, ExportOptions())
    assert results is not None
    assert "v: primary is broken on purpose" in (results.provenance.notes or "")


async def test_chat_model_forwards_proxy_params(tmp_path: Path) -> None:
    h = _harness(tmp_path)

    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        model = ctx.chat_model("broken", proxy={"tags": ["l8"]}, expect=True)
        await model.ainvoke(f"What is {q.a} * {q.b}?")
        return Out(answered=True)

    await run_lesson(_lesson(fn, GatewayExpectations(cache=True)), RunOptions(sample=1), h.deps)
    [sent] = [r for r in h.gateway.requests if r.role == "broken"]
    assert sent.proxy == {"tags": ["l8"]} and sent.expect


# --- EXT-4 ------------------------------------------------------------------------------


def _scripted(error: Exception) -> Callable[[ChatRequest], FakeReply | str]:
    def respond(req: ChatRequest) -> FakeReply | str:
        return FakeReply(error=error) if req.alias == "demo-broken-primary" else "ok"

    return respond


async def _try(q: Question, ctx: RunContext, _: None) -> Out:
    r = await ctx.try_chat("broken", _ask(q), proxy={"disable_fallbacks": True})
    if isinstance(r, GatewayError):
        return Out(answered=False, error=r)
    return Out(answered=True, served=r.upstream_model)


async def test_refused_connection_is_one_attempt_and_an_ok_sample(tmp_path: Path) -> None:
    refused = TransportError("/v1/chat/completions: connection error: refused")
    h = _harness(tmp_path, _scripted(refused), lab=LabConfig(warmup_calls=0))
    lesson = _lesson(_try, GatewayExpectations(errors_as_data=True, note="closed port"))
    summary = await run_lesson(lesson, RunOptions(sample=3), h.deps)
    assert summary.status == "complete"
    assert len(h.gateway.requests) == 3  # no retries
    records = _records(h)
    assert {r.status for r in records} == {"ok"}
    [call] = records[0].calls
    assert (
        call.error is not None and call.error.kind == "connection" and call.usage.total_tokens == 0
    )
    assert call.latency_ms > 0 and records[0].excluded_ms == 0
    results, issues = load_results(lesson, h.deps, ExportOptions())
    assert results is not None and not [i for i in issues if i.blocking]


async def test_guardrail_400_is_classified_as_guardrail(tmp_path: Path) -> None:
    blocked = GatewayHttpError("/v1/chat/completions", 400, GUARD_BODY)
    h = _harness(tmp_path, _scripted(blocked))
    await run_lesson(
        _lesson(_try, GatewayExpectations(errors_as_data=True)), RunOptions(sample=1), h.deps
    )
    out = _records(h)[0].output
    assert isinstance(out, dict) and out["error"]["kind"] == "guardrail"
    assert out["error"]["status"] == 400
    assert classify_gateway_error(400, '{"error": "bad request"}') == "client"
    assert classify_gateway_error(503) == "server"
    assert classify_gateway_error(None, timeout=True) == "timeout"
    assert not [r for r in h.gateway.requests if r.role == "warmup" and r.alias != "chat-small"]


@respx.mock
async def test_litellm_400_raises_a_typed_http_error() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(400, content=GUARD_BODY.encode())
    )
    gw = LiteLLMGateway(base_url=BASE, api_key="k", clock=VirtualClock(), timeout_s=5)
    req = ChatRequest(role="g", alias="chat-resilient", messages=(Message(role="user"),))
    with pytest.raises(GatewayRequestError) as info:
        await gw.complete(req)
    assert info.value.status == 400
    assert classify_gateway_error(info.value.status, info.value.body) == "guardrail"


async def test_try_chat_outside_an_errors_as_data_variant_is_a_config_error(
    tmp_path: Path,
) -> None:
    with pytest.raises(ConfigError, match="errors_as_data"):
        await run_lesson(
            _lesson(_try, GatewayExpectations(cache=True)),
            RunOptions(sample=1),
            _harness(tmp_path).deps,
        )


async def test_raised_transport_errors_still_count_toward_e5(tmp_path: Path) -> None:
    def respond(req: ChatRequest) -> FakeReply | str:
        if req.alias == "chat-small" and req.role == "guard":
            return FakeReply(error=TransportError("503", status=503))
        return "ok"

    h = _harness(tmp_path, respond, lab=LabConfig(warmup_calls=0, min_samples_for_abort=1000))

    async def fn(q: Question, ctx: RunContext, _: None) -> Out:
        await ctx.chat("guard", _ask(q))  # an uncovered call that raises
        return await _try(q, ctx, None)

    lesson = _lesson(fn, GatewayExpectations(errors_as_data=True), frozenset({"guard"}))
    await run_lesson(lesson, RunOptions(sample=2), h.deps)
    assert {r.status for r in _records(h)} == {"transport_error"}
