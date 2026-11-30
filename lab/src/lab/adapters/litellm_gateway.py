"""The live gateway: LiteLLM's OpenAI-compatible API, always streamed (spec §4.4).

Streaming gives TTFT; `stream_options.include_usage` gives exact usage in the last chunk.
A stream without usage is a transport error (the run would otherwise be unpriceable).
Header names below are LiteLLM's documented response headers; spike S1 confirms them live.
Plain httpx rather than the openai SDK: openai 3.x ships its own HTTP stack (httpx2), and one
stack keeps the adapter mockable with respx.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from lab.adapters.opencode_usage import user_agent
from lab.domain.models import upstream_id
from lab.domain.opencode_go import looks_like_quota_error
from lab.domain.types import (
    ChatRequest,
    ChatResult,
    EmbedResult,
    Message,
    RerankItem,
    RerankResult,
    ToolCall,
    ToolSpec,
    Usage,
)
from lab.ports import (
    CALL_SCOPE,
    GATEWAY_SESSION,
    Clock,
    GatewayHttpError,
    ModelInfo,
    ProviderQuotaExhausted,
    QuotaProbe,
    TransportError,
)

COST_HEADER = "x-litellm-response-cost"
FALLBACKS_HEADER = "x-litellm-attempted-fallbacks"
DEPLOYMENT_HEADER = "x-litellm-model-id"
SESSION_HEADER = "x-opencode-session"
CACHE_HEADERS = ("x-litellm-cache-hit", "x-litellm-cache-key")


def _message(m: Message) -> dict[str, Any]:
    out: dict[str, Any] = {"role": m.role, "content": m.content}
    if m.tool_calls:
        out["tool_calls"] = [
            {"id": t.id, "type": "function", "function": {"name": t.name, "arguments": t.arguments}}
            for t in m.tool_calls
        ]
    if m.tool_call_id is not None:
        out["tool_call_id"] = m.tool_call_id
    if m.name is not None:
        out["name"] = m.name
    return out


def _tool(t: ToolSpec) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
    }


def _tool_choice(choice: str) -> Any:
    return json.loads(choice) if choice.startswith("{") else choice


def _cost(headers: Mapping[str, str]) -> float | None:
    raw = headers.get(COST_HEADER)
    try:
        return float(raw) if raw not in (None, "", "None") else None
    except ValueError:
        return None


def _cache_hit(headers: Mapping[str, str]) -> bool:
    flag = headers.get(CACHE_HEADERS[0])
    if flag is not None:
        return flag.lower() == "true"
    return bool(headers.get(CACHE_HEADERS[1]))


def _int_header(headers: Mapping[str, str], name: str) -> int:
    try:
        return int(headers.get(name) or 0)
    except ValueError:
        return 0


def _retry_after(headers: Mapping[str, str] | None) -> float | None:
    if not headers:
        return None
    try:
        return float(headers.get("retry-after", ""))
    except ValueError:
        return None


def _status_error(path: str, resp: httpx.Response) -> TransportError | None:
    """429 and 5xx retry; other 4xx are lesson or config bugs and propagate."""
    if resp.status_code == 429 or resp.status_code >= 500:
        return TransportError(
            f"{path}: HTTP {resp.status_code}",
            retry_after_s=_retry_after(resp.headers),
            status=resp.status_code,
        )
    return None


class GatewayRequestError(GatewayHttpError):
    """A 4xx answer from LiteLLM (kept for callers that catch the adapter's name)."""


@dataclass
class _ToolDelta:
    id: str = ""
    name: str = ""
    arguments: list[str] = field(default_factory=list)


def _usage(raw: Mapping[str, Any]) -> Usage:
    details = raw.get("prompt_tokens_details") or {}
    completion = raw.get("completion_tokens_details") or {}
    return Usage(
        prompt_tokens=int(raw.get("prompt_tokens") or 0),
        completion_tokens=int(raw.get("completion_tokens") or 0),
        cached_prompt_tokens=int(details.get("cached_tokens") or 0),
        reasoning_tokens=int(completion.get("reasoning_tokens") or 0),
    )


class LiteLLMGateway:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        clock: Clock,
        timeout_s: float,
        upstreams: Mapping[str, str] | None = None,
        dimensions: Mapping[str, int] | None = None,
        http_client: httpx.AsyncClient | None = None,
        quota: QuotaProbe | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._dimensions = dict(dimensions or {})  # alias -> expected embedding size
        self._clock = clock
        self._timeout = timeout_s
        self._upstreams = dict(upstreams or {})  # alias -> upstream, when chunks echo the alias
        self._http = http_client or httpx.AsyncClient(timeout=timeout_s)
        self._quota = quota
        # Go rejects calls without a session; used only outside any run, prepare or doctor.
        self._fallback_session = f"lab-adhoc-{uuid.uuid4().hex[:12]}"

    async def aclose(self) -> None:
        await self._http.aclose()

    def _served(self, alias: str, reported: str | None) -> str:
        if not reported or reported == alias:
            return self._upstreams.get(alias, alias)
        return upstream_id(reported)

    def _headers(self, session: str | None = None) -> dict[str, str]:
        headers = {
            "User-Agent": user_agent(),
            SESSION_HEADER: session or GATEWAY_SESSION.get() or self._fallback_session,
        }
        scope = CALL_SCOPE.get()
        if scope and scope.traceparent:
            headers["traceparent"] = scope.traceparent
        return headers

    async def complete(self, req: ChatRequest) -> ChatResult:
        kwargs: dict[str, Any] = {
            "model": req.alias,
            "messages": [_message(m) for m in req.messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": req.temperature,
        }
        if req.tools:
            kwargs["tools"] = [_tool(t) for t in req.tools]
        if req.tool_choice is not None:
            kwargs["tool_choice"] = _tool_choice(req.tool_choice)
        if req.response_format is not None:
            kwargs["response_format"] = req.response_format
        if req.seed is not None:
            kwargs["seed"] = req.seed
        if req.max_tokens is not None:
            kwargs["max_tokens"] = req.max_tokens
        if req.extra:
            kwargs["extra_body"] = dict(req.extra)
        kwargs.update(req.proxy)  # LiteLLM reads its own features from top-level keys

        start = self._clock.monotonic_ms()
        ttft: float | None = None
        content: list[str] = []
        tools: dict[int, _ToolDelta] = {}
        finish: str | None = None
        model: str | None = None
        fingerprint: str | None = None
        usage: Usage | None = None
        path = "/v1/chat/completions"
        try:
            async with self._http.stream(
                "POST", f"{self._base}{path}", json=kwargs, headers=self._auth(req.session)
            ) as resp:
                if resp.status_code >= 400:
                    await resp.aread()
                    await self._raise_for(path, resp)
                headers = resp.headers
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if "error" in chunk:
                        raise TransportError(f"{path}: stream error {chunk['error']}")
                    model = chunk.get("model") or model
                    fingerprint = chunk.get("system_fingerprint") or fingerprint
                    if chunk.get("usage"):
                        usage = _usage(chunk["usage"])
                    for choice in chunk.get("choices") or ():
                        delta = choice.get("delta") or {}
                        produced = False
                        if delta.get("content"):
                            content.append(delta["content"])
                            produced = True
                        for tc in delta.get("tool_calls") or ():
                            slot = tools.setdefault(int(tc.get("index", 0)), _ToolDelta())
                            if tc.get("id"):
                                slot.id = tc["id"]
                            fn = tc.get("function") or {}
                            if fn.get("name"):
                                slot.name += fn["name"]
                                produced = True
                            if fn.get("arguments"):
                                slot.arguments.append(fn["arguments"])
                                produced = True
                        if produced and ttft is None:
                            ttft = self._clock.monotonic_ms() - start
                        if choice.get("finish_reason"):
                            finish = choice["finish_reason"]
        except httpx.TimeoutException as exc:
            raise TransportError(f"{path}: timeout: {exc}", timeout=True) from exc
        except httpx.TransportError as exc:
            raise TransportError(f"{path}: connection error: {exc}") from exc
        latency = self._clock.monotonic_ms() - start
        if usage is None:
            raise TransportError("stream ended without usage (stream_options.include_usage)")
        return ChatResult(
            content="".join(content) if content else None,
            tool_calls=tuple(
                ToolCall(id=t.id or f"call_{i}", name=t.name, arguments="".join(t.arguments))
                for i, t in sorted(tools.items())
            ),
            finish_reason=finish,
            usage=usage,
            ttft_ms=round(ttft, 3) if ttft is not None else None,
            latency_ms=round(latency, 3),
            upstream_model=self._served(req.alias, model),
            system_fingerprint=fingerprint,
            gateway_cost_usd=_cost(headers),
            cache_hit=_cache_hit(headers),
            attempted_fallbacks=_int_header(headers, FALLBACKS_HEADER),
            deployment_id=headers.get(DEPLOYMENT_HEADER) or None,
        )

    async def embed(self, texts: Sequence[str], *, alias: str) -> EmbedResult:
        start = self._clock.monotonic_ms()
        body = (await self._post("/v1/embeddings", {"model": alias, "input": list(texts)})).json()
        if not body.get("usage"):
            raise TransportError("embedding response without usage")
        ordered = sorted(body["data"], key=lambda d: int(d["index"]))
        vectors = tuple(tuple(float(x) for x in d["embedding"]) for d in ordered)
        expected = self._dimensions.get(alias)
        wrong = {len(v) for v in vectors} - {expected} if expected else set()
        if wrong:
            raise ValueError(f"{alias} returned {sorted(wrong)}-dim vectors, expected {expected}")
        return EmbedResult(
            vectors=vectors,
            usage=Usage(prompt_tokens=int(body["usage"].get("prompt_tokens") or 0)),
            latency_ms=round(self._clock.monotonic_ms() - start, 3),
            upstream_model=self._served(alias, body.get("model")),
        )

    def _auth(self, session: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", **self._headers(session)}

    async def _raise_for(self, path: str, resp: httpx.Response) -> None:
        if resp.status_code == 429:
            await self._raise_if_quota_exhausted(path, resp)
        transport = _status_error(path, resp)
        if transport is not None:
            raise transport
        raise GatewayRequestError(path, resp.status_code, resp.text)

    async def _raise_if_quota_exhausted(self, path: str, resp: httpx.Response) -> None:
        """A 429 is pacing (retried) unless Go's allowance is spent: the body says so, or
        `/v1/usage` reports a `rate-limited` window."""
        usage = await self._quota() if self._quota is not None else None
        window = usage.exhausted() if usage is not None else None
        if window is not None:
            raise ProviderQuotaExhausted(
                f"{path}: OpenCode Go allowance exhausted ({window.describe()})",
                resets_at=window.resets_at,
            )
        if looks_like_quota_error(resp.status_code, resp.text):
            raise ProviderQuotaExhausted(f"{path}: provider allowance exhausted: {resp.text[:200]}")

    async def _post(self, path: str, payload: dict[str, Any]) -> httpx.Response:
        try:
            resp = await self._http.post(f"{self._base}{path}", json=payload, headers=self._auth())
        except httpx.TimeoutException as exc:
            raise TransportError(f"{path}: timeout: {exc}", timeout=True) from exc
        except httpx.TransportError as exc:
            raise TransportError(f"{path}: connection error: {exc}") from exc
        if resp.status_code >= 400:
            await self._raise_for(path, resp)
        return resp

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult:
        start = self._clock.monotonic_ms()
        resp = await self._post(
            "/rerank", {"model": alias, "query": query, "documents": list(docs), "top_n": top_n}
        )
        body = resp.json()
        tokens = (body.get("meta") or {}).get("tokens") or {}
        return RerankResult(
            items=tuple(
                RerankItem(index=int(r["index"]), score=float(r["relevance_score"]))
                for r in body.get("results", [])
            ),
            usage=Usage(prompt_tokens=int(tokens.get("input_tokens") or 0)),
            latency_ms=round(self._clock.monotonic_ms() - start, 3),
            upstream_model=self._served(alias, body.get("model")),
        )

    async def model_info(self) -> list[ModelInfo]:
        resp = await self._http.get(
            f"{self._base}/model/info", headers={"Authorization": f"Bearer {self._key}"}
        )
        resp.raise_for_status()
        out: list[ModelInfo] = []
        for row in resp.json().get("data", []):
            info = row.get("model_info") or {}
            out.append(
                ModelInfo(
                    alias=row["model_name"],
                    litellm_model=(row.get("litellm_params") or {}).get("model", ""),
                    input_cost_per_token=info.get("input_cost_per_token"),
                    output_cost_per_token=info.get("output_cost_per_token"),
                )
            )
        return out

    async def resolve_upstreams(self, aliases: set[str]) -> dict[str, str]:
        """alias -> normalized upstream id, as the gateway is configured right now."""
        infos = {m.alias: m for m in await self.model_info()}
        return {a: upstream_id(infos[a].litellm_model) for a in aliases if a in infos}


class TeiReranker:
    """Direct TEI `/rerank` (fallback when the gateway alias `rerank` is unavailable)."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        clock: Clock,
        timeout_s: float,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._model = model
        self._clock = clock
        self._timeout = timeout_s
        self._http = http_client

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult:
        start = self._clock.monotonic_ms()
        client = self._http or httpx.AsyncClient(timeout=self._timeout)
        try:
            resp = await client.post(
                f"{self._base}/rerank", json={"query": query, "texts": list(docs)}
            )
        except httpx.HTTPError as exc:
            raise TransportError(f"tei rerank: {exc}") from exc
        finally:
            if self._http is None:
                await client.aclose()
        if resp.status_code == 429 or resp.status_code >= 500:
            raise TransportError(f"tei rerank: HTTP {resp.status_code}")
        resp.raise_for_status()
        ranked = sorted(resp.json(), key=lambda r: -float(r["score"]))[:top_n]
        return RerankResult(
            items=tuple(RerankItem(index=int(r["index"]), score=float(r["score"])) for r in ranked),
            usage=Usage(),
            latency_ms=round(self._clock.monotonic_ms() - start, 3),
            upstream_model=self._model,
        )
