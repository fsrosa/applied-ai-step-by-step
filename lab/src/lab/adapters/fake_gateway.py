"""Scripted gateway, embedder and reranker for tests and for previews before the API key exists.
Usage and timings are synthetic but deterministic; nothing touches the network."""

from __future__ import annotations

import hashlib
import json
import math
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from lab.domain.hashing import request_hash
from lab.domain.types import (
    JSON,
    ChatRequest,
    ChatResult,
    EmbedResult,
    FakeReply,
    RerankItem,
    RerankResult,
    Usage,
)
from lab.ports import CALL_SCOPE, Clock

__all__ = ["FakeGateway", "FakeReply", "FakeReranker", "HashEmbedder", "Responder"]


type Responder = Callable[[ChatRequest], FakeReply | str]


def approx_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


def _stable_fraction(*parts: str) -> float:
    digest = hashlib.sha256("|".join(parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _request_text(req: ChatRequest) -> str:
    text = " ".join(m.content or "" for m in req.messages)
    if req.tools:
        text += json.dumps([t.model_dump(mode="json") for t in req.tools])
    return text


@dataclass
class FakeGateway:
    """Answers with `responder(request)` (or the next queued reply). Latency is a deterministic
    function of the request; the gateway sleeps it on `clock` so wall times are realistic."""

    upstreams: Mapping[str, str]  # alias -> upstream model id
    responder: Responder | None = None
    queue: deque[FakeReply | str] = field(default_factory=deque)
    clock: Clock | None = None
    base_latency_ms: float = 400.0
    ms_per_output_token: float = 12.0
    requests: list[ChatRequest] = field(default_factory=list)
    # Generations per sampled trace id, shaped like Langfuse observations (`FakeTraceReader`).
    traces: dict[str, list[JSON]] = field(default_factory=dict)

    async def complete(self, req: ChatRequest) -> ChatResult:
        self.requests.append(req)
        reply = self._next(req)
        if isinstance(reply, str):
            reply = FakeReply(content=reply)
        if reply.error is not None:
            if self.clock is not None:
                await self.clock.sleep(0.05)
            raise reply.error
        out_text = (reply.content or "") + "".join(t.name + t.arguments for t in reply.tool_calls)
        usage = reply.usage or Usage(
            prompt_tokens=approx_tokens(_request_text(req)),
            completion_tokens=approx_tokens(out_text),
        )
        jitter = 0.75 + 0.5 * _stable_fraction(request_hash(req))
        latency = reply.latency_ms or round(
            (self.base_latency_ms + usage.completion_tokens * self.ms_per_output_token) * jitter, 1
        )
        if self.clock is not None:
            await self.clock.sleep(latency / 1000)
        self._trace(req, usage, latency)
        return ChatResult(
            content=reply.content,
            tool_calls=reply.tool_calls,
            finish_reason="tool_calls" if reply.tool_calls else "stop",
            usage=usage,
            ttft_ms=round(latency * 0.35, 1),
            latency_ms=latency,
            upstream_model=reply.upstream_model or self.upstreams.get(req.alias, req.alias),
            cache_hit=reply.cache_hit,
            attempted_fallbacks=reply.attempted_fallbacks,
        )

    def _trace(self, req: ChatRequest, usage: Usage, latency_ms: float) -> None:
        scope = CALL_SCOPE.get()
        parent = scope.traceparent if scope is not None else None
        if not parent or not parent.endswith("-01"):
            return
        raw_meta = req.proxy.get("metadata")
        meta = raw_meta if isinstance(raw_meta, dict) else {}
        self.traces.setdefault(parent.split("-")[1], []).append(
            {
                "type": "GENERATION",
                "name": f"generation-{req.role}",
                "latency": latency_ms / 1000,
                "usage": {"input": usage.prompt_tokens, "output": usage.completion_tokens},
                "promptName": meta.get("existing_prompt_name"),
                "promptVersion": meta.get("existing_prompt_version"),
            }
        )

    def _next(self, req: ChatRequest) -> FakeReply | str:
        if self.queue:
            return self.queue.popleft()
        if self.responder is not None:
            return self.responder(req)
        return FakeReply(content="{}")


@dataclass
class HashEmbedder:
    """Deterministic bag-of-words embeddings (1024 dims, unit length): texts sharing words are
    close, so retrieval tests behave plausibly."""

    upstreams: Mapping[str, str]
    dimensions: int = 1024
    calls: int = 0

    async def embed(self, texts: Sequence[str], *, alias: str) -> EmbedResult:
        self.calls += 1
        vectors = tuple(self.vector(t) for t in texts)
        tokens = sum(approx_tokens(t) for t in texts)
        return EmbedResult(
            vectors=vectors,
            usage=Usage(prompt_tokens=tokens),
            latency_ms=20.0 + len(texts),
            upstream_model=self.upstreams.get(alias, alias),
        )

    def vector(self, text: str) -> tuple[float, ...]:
        v = [0.0] * self.dimensions
        for word in text.lower().split():
            h = int.from_bytes(hashlib.sha256(word.encode()).digest()[:4], "big")
            v[h % self.dimensions] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return tuple(x / norm for x in v)


@dataclass
class FakeReranker:
    """Scores documents by word overlap with the query."""

    upstreams: Mapping[str, str]

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult:
        q = set(query.lower().split())
        scored = sorted(
            (
                RerankItem(index=i, score=len(q & set(d.lower().split())) / (len(q) or 1))
                for i, d in enumerate(docs)
            ),
            key=lambda item: (-item.score, item.index),
        )
        return RerankResult(
            items=tuple(scored[:top_n]),
            usage=Usage(prompt_tokens=approx_tokens(query + " ".join(docs))),
            latency_ms=35.0,
            upstream_model=self.upstreams.get(alias, alias),
        )
