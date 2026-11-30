"""Cassettes: record real gateway responses once, replay them offline (spec §4.4, mode `replay`).

Layout: `<root>/<lesson>/<request hash>.json`. Only the first `samples_per_variant` samples of
the seeded prefix are recorded (plus warmup and prepare calls, which have no sample), so
cassettes stay small; a replay that needs anything else fails the run instead of calling out.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from lab.domain.hashing import canonical, request_hash, sha256_hex
from lab.domain.types import ChatRequest, ChatResult, EmbedResult, RerankResult
from lab.ports import (
    CALL_SCOPE,
    ChatGateway,
    Clock,
    EmbeddingBackend,
    FatalGatewayError,
    RerankBackend,
)


class CassetteMissError(FatalGatewayError):
    pass


def _embed_key(texts: Sequence[str], alias: str) -> str:
    return sha256_hex(canonical({"kind": "embed", "alias": alias, "texts": list(texts)}))[:24]


def _rerank_key(query: str, docs: Sequence[str], top_n: int, alias: str) -> str:
    payload = {"kind": "rerank", "alias": alias, "query": query, "docs": list(docs), "n": top_n}
    return sha256_hex(canonical(payload))[:24]


class CassetteStore:
    def __init__(self, root: Path, lesson_id: str) -> None:
        self.dir = root / lesson_id

    def path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def read(self, key: str) -> dict[str, Any]:
        path = self.path(key)
        if not path.exists():
            raise CassetteMissError(
                f"no cassette {path.name} in {self.dir}; record with `lab run --record-cassettes`"
            )
        data: dict[str, Any] = json.loads(path.read_text())
        return data

    def write(self, key: str, data: dict[str, Any]) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.path(key).with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        tmp.replace(self.path(key))

    def keys(self) -> set[str]:
        return {p.stem for p in self.dir.glob("*.json")} if self.dir.exists() else set()


class ReplayGateway:
    """Serves recorded responses; sleeps the recorded latency on `clock` (a virtual clock)."""

    def __init__(self, store: CassetteStore, clock: Clock) -> None:
        self._store = store
        self._clock = clock
        self.served: list[str] = []

    async def _serve(self, key: str) -> dict[str, Any]:
        data = self._store.read(key)
        self.served.append(key)
        result: dict[str, Any] = data["result"]
        await self._clock.sleep(float(result.get("latency_ms", 0.0)) / 1000)
        return result

    async def complete(self, req: ChatRequest) -> ChatResult:
        return ChatResult.model_validate(await self._serve(request_hash(req)))

    async def embed(self, texts: Sequence[str], *, alias: str) -> EmbedResult:
        return EmbedResult.model_validate(await self._serve(_embed_key(texts, alias)))

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult:
        key = _rerank_key(query, docs, top_n, alias)
        return RerankResult.model_validate(await self._serve(key))


class RecordingGateway:
    """Passes calls to the live backends and records those inside the cassette window."""

    def __init__(
        self,
        store: CassetteStore,
        chat: ChatGateway,
        *,
        embedder: EmbeddingBackend | None = None,
        reranker: RerankBackend | None = None,
        samples_per_variant: int = 5,
    ) -> None:
        self._store = store
        self._chat = chat
        self._embedder = embedder
        self._reranker = reranker
        self._limit = samples_per_variant
        self.recorded: list[str] = []

    def _in_window(self) -> bool:
        scope = CALL_SCOPE.get()
        return scope is None or scope.sample_index < self._limit

    def _keep(self, key: str, kind: str, request: Any, result: Any) -> None:
        if self._in_window():
            self._store.write(key, {"kind": kind, "request": request, "result": result})
            self.recorded.append(key)

    async def complete(self, req: ChatRequest) -> ChatResult:
        result = await self._chat.complete(req)
        self._keep(
            request_hash(req),
            "chat",
            req.model_dump(mode="json", exclude={"role"}),
            result.model_dump(mode="json"),
        )
        return result

    async def embed(self, texts: Sequence[str], *, alias: str) -> EmbedResult:
        if self._embedder is None:
            raise RuntimeError("no embedding backend to record from")
        result = await self._embedder.embed(texts, alias=alias)
        request = {"alias": alias, "texts": list(texts)}
        self._keep(_embed_key(texts, alias), "embed", request, result.model_dump(mode="json"))
        return result

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult:
        if self._reranker is None:
            raise RuntimeError("no rerank backend to record from")
        result = await self._reranker.rerank(query, docs, top_n, alias=alias)
        request = {"alias": alias, "query": query, "docs": list(docs), "top_n": top_n}
        key = _rerank_key(query, docs, top_n, alias)
        self._keep(key, "rerank", request, result.model_dump(mode="json"))
        return result
