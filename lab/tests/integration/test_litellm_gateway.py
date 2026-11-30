import json
from typing import Any

import httpx
import pytest
import respx

from lab.adapters.clock import VirtualClock
from lab.adapters.litellm_gateway import LiteLLMGateway, TeiReranker
from lab.domain.types import ChatRequest, Message, ToolSpec
from lab.ports import CALL_SCOPE, CallScope, TransportError

BASE = "http://gateway.test"
UPSTREAMS = {"chat-small": "deepseek-v4.1-flash", "embed": "bge-m3"}


def _sse(chunks: list[dict[str, Any]]) -> bytes:
    lines = [f"data: {json.dumps(c)}\n\n" for c in chunks]
    return ("".join(lines) + "data: [DONE]\n\n").encode()


def _chunk(delta: dict[str, Any], finish: str | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "id": "c1",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "deepseek-v4.1-flash",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        **extra,
    }


USAGE_CHUNK = {
    "id": "c1",
    "object": "chat.completion.chunk",
    "created": 1,
    "model": "deepseek-v4.1-flash",
    "choices": [],
    "usage": {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "total_tokens": 17,
        "prompt_tokens_details": {"cached_tokens": 4},
    },
}


def _gateway(**kw: Any) -> LiteLLMGateway:
    return LiteLLMGateway(
        base_url=BASE,
        api_key="sk-test",
        clock=VirtualClock(),
        timeout_s=5,
        upstreams=UPSTREAMS,
        dimensions={"embed": 3},
        http_client=httpx.AsyncClient(),
        **kw,
    )


def _req(**kw: Any) -> ChatRequest:
    return ChatRequest(
        role="generator", alias="chat-small", messages=(Message(role="user", content="hi"),), **kw
    )


@respx.mock
async def test_streams_content_usage_and_gateway_headers() -> None:
    route = respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            content=_sse(
                [
                    _chunk({"role": "assistant", "content": "Hel"}),
                    _chunk({"content": "lo"}, finish="stop"),
                    USAGE_CHUNK,
                ]
            ),
            headers={
                "content-type": "text/event-stream",
                "x-litellm-response-cost": "0.000123",
                "x-litellm-cache-hit": "False",
            },
        )
    )
    CALL_SCOPE.set(
        CallScope(
            lesson="l",
            variant="v",
            sample_id="s",
            sample_index=0,
            traceparent="00-" + "a" * 32 + "-" + "b" * 16 + "-01",
        )
    )
    result = await _gateway().complete(
        _req(seed=7, max_tokens=64, response_format={"type": "json_object"})
    )
    assert result.content == "Hello"
    assert result.finish_reason == "stop"
    assert result.usage.prompt_tokens == 12
    assert result.usage.cached_prompt_tokens == 4
    assert result.upstream_model == "deepseek-v4.1-flash"
    assert result.gateway_cost_usd == pytest.approx(0.000123)
    assert result.cache_hit is False
    assert result.ttft_ms is not None
    sent = json.loads(route.calls.last.request.content)
    assert sent["stream"] is True
    assert sent["stream_options"] == {"include_usage": True}
    assert sent["seed"] == 7 and sent["max_tokens"] == 64
    assert sent["response_format"] == {"type": "json_object"}
    assert route.calls.last.request.headers["traceparent"].startswith("00-aaaa")


@respx.mock
async def test_assembles_tool_call_deltas_and_named_tool_choice() -> None:
    route = respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            content=_sse(
                [
                    _chunk(
                        {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "add", "arguments": '{"a": '},
                                }
                            ]
                        }
                    ),
                    _chunk(
                        {"tool_calls": [{"index": 0, "function": {"arguments": "1}"}}]},
                        finish="tool_calls",
                    ),
                    USAGE_CHUNK,
                ]
            ),
            headers={"content-type": "text/event-stream"},
        )
    )
    tool = ToolSpec(name="add", description="Add.", parameters={"type": "object"})
    result = await _gateway().complete(
        _req(tools=(tool,), tool_choice='{"type": "function", "function": {"name": "add"}}')
    )
    assert result.content is None
    assert [(t.id, t.name, t.arguments) for t in result.tool_calls] == [
        ("call_1", "add", '{"a": 1}')
    ]
    assert result.gateway_cost_usd is None
    sent = json.loads(route.calls.last.request.content)
    assert sent["tool_choice"] == {"type": "function", "function": {"name": "add"}}
    assert sent["tools"][0]["function"]["name"] == "add"


@respx.mock
async def test_missing_usage_is_a_transport_error() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            content=_sse([_chunk({"content": "x"}, finish="stop")]),
            headers={"content-type": "text/event-stream"},
        )
    )
    with pytest.raises(TransportError, match="without usage"):
        await _gateway().complete(_req())


@respx.mock
async def test_429_maps_to_transport_error_with_retry_after() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            429, json={"error": {"message": "slow down"}}, headers={"retry-after": "3"}
        )
    )
    with pytest.raises(TransportError) as info:
        await _gateway().complete(_req())
    assert info.value.retry_after_s == 3.0


@respx.mock
async def test_openrouter_high_demand_503_is_retryable() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            503,
            json={"error": {"message": "OpenrouterException - model experiencing high demand"}},
        )
    )
    with pytest.raises(TransportError, match="HTTP 503"):
        await _gateway().complete(_req())


@respx.mock
async def test_an_error_event_inside_the_stream_is_retryable() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            content=_sse([{"error": {"message": "high demand", "code": 503}}]),
            headers={"content-type": "text/event-stream"},
        )
    )
    with pytest.raises(TransportError, match="stream error"):
        await _gateway().complete(_req())


@respx.mock
async def test_400_is_not_retried() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(400, json={"error": {"message": "bad response_format"}})
    )
    with pytest.raises(Exception) as info:
        await _gateway().complete(_req())
    assert not isinstance(info.value, TransportError)


@respx.mock
async def test_connection_error_is_a_transport_error() -> None:
    respx.post(f"{BASE}/v1/chat/completions").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(TransportError, match="connection"):
        await _gateway().complete(_req())


@respx.mock
async def test_embed_orders_vectors_and_checks_dimensions() -> None:
    def body(dims: int) -> dict[str, Any]:
        return {
            "object": "list",
            "model": "bge-m3",
            "data": [
                {"object": "embedding", "index": 1, "embedding": [0.0] * dims},
                {"object": "embedding", "index": 0, "embedding": [1.0] * dims},
            ],
            "usage": {"prompt_tokens": 6, "total_tokens": 6},
        }

    route = respx.post(f"{BASE}/v1/embeddings").mock(return_value=httpx.Response(200, json=body(3)))
    result = await _gateway().embed(["a", "b"], alias="embed")
    assert result.vectors[0] == (1.0, 1.0, 1.0)
    assert result.usage.prompt_tokens == 6
    assert result.upstream_model == "bge-m3"

    route.mock(return_value=httpx.Response(200, json=body(4)))
    with pytest.raises(ValueError, match="expected 3"):
        await _gateway().embed(["a", "b"], alias="embed")


@respx.mock
async def test_model_info_resolves_normalized_upstreams() -> None:
    respx.get(f"{BASE}/model/info").mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "model_name": "chat-small",
                        "litellm_params": {"model": "openai/deepseek-v4.1-flash"},
                        "model_info": {"input_cost_per_token": 1.2e-7},
                    },
                    {
                        "model_name": "rerank",
                        "litellm_params": {"model": "huggingface/BAAI/bge-reranker-base"},
                        "model_info": {},
                    },
                ]
            },
        )
    )
    resolved = await _gateway().resolve_upstreams({"chat-small", "rerank", "judge"})
    assert resolved == {"chat-small": "deepseek-v4.1-flash", "rerank": "BAAI/bge-reranker-base"}


@respx.mock
async def test_gateway_and_tei_rerank() -> None:
    respx.post(f"{BASE}/rerank").mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {"index": 1, "relevance_score": 0.9},
                    {"index": 0, "relevance_score": 0.1},
                ],
                "meta": {"tokens": {"input_tokens": 9}},
            },
        )
    )
    result = await _gateway().rerank("q", ["a", "b"], 2, alias="rerank")
    assert [i.index for i in result.items] == [1, 0]
    assert result.usage.prompt_tokens == 9

    respx.post("http://tei.test/rerank").mock(
        return_value=httpx.Response(
            200, json=[{"index": 0, "score": 0.2}, {"index": 1, "score": 0.8}]
        )
    )
    tei = TeiReranker(
        base_url="http://tei.test",
        model="BAAI/bge-reranker-base",
        clock=VirtualClock(),
        timeout_s=5,
    )
    ranked = await tei.rerank("q", ["a", "b"], 1, alias="rerank")
    assert [i.index for i in ranked.items] == [1]
