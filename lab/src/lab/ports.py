"""Ports: everything the orchestration needs from the outside world (spec §4.3)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from lesson_contract import Catalog, Issue, Lesson

from lab.domain.types import (
    JSON,
    ChatRequest,
    ChatResult,
    EmbedResult,
    RerankResult,
    RunKey,
    RunManifest,
    SampleRecord,
    SpendEntry,
    Usage,
)

if TYPE_CHECKING:
    from lab.adapters.prompt_registry import PromptRef
    from lab.domain.conversion import Conversion, ConvertOptions
    from lab.domain.datasets import LockEntry, SourceMeta
    from lab.domain.opencode_go import GoUsage
    from lab.lesson_api import DatasetInfo, Scores

__all__ = [
    "CALL_SCOPE",
    "GATEWAY_SESSION",
    "CallScope",
    "ChatGateway",
    "ChatRequest",
    "ChatResult",
    "Clock",
    "ContractIO",
    "DatasetFetcher",
    "DatasetLock",
    "DatasetSourceBackend",
    "DocumentConverter",
    "EmbeddingBackend",
    "FatalGatewayError",
    "GatewayHttpError",
    "GitInfo",
    "Hit",
    "KeywordDoc",
    "KeywordIndex",
    "ModelInfo",
    "PromptRegistry",
    "ProviderQuotaExhausted",
    "QuotaProbe",
    "RerankBackend",
    "ResultStore",
    "SpanHandle",
    "SpendLedger",
    "TokenCounter",
    "TraceReader",
    "Tracer",
    "TransportError",
    "VectorItem",
    "VectorStore",
    "VectorStoreFactory",
]


class TransportError(Exception):
    """A retryable transport failure: 429, 5xx, connection error, timeout, missing usage.
    `status` is the HTTP status when there was an answer; `timeout` marks a timeout."""

    def __init__(
        self,
        message: str,
        *,
        retry_after_s: float | None = None,
        status: int | None = None,
        timeout: bool = False,
    ) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s
        self.status = status
        self.timeout = timeout


class GatewayHttpError(RuntimeError):
    """A 4xx answer (bad request, auth, unknown alias, guardrail block): not retried."""

    def __init__(self, path: str, status: int, body: str) -> None:
        super().__init__(f"{path}: HTTP {status}: {body[:500]}")
        self.status = status
        self.body = body


class FatalGatewayError(Exception):
    """Stops the whole run instead of failing one sample (e.g. a replay cassette miss)."""


class ProviderQuotaExhausted(FatalGatewayError):
    """The provider's subscription allowance is spent (OpenCode Go `rate-limited`). Never
    retried: the run stops, completed samples stay cached, and a rerun resumes from them."""

    def __init__(self, message: str, *, resets_at: dt.datetime | None = None) -> None:
        reset = f"; resets {resets_at:%Y-%m-%d %H:%M} UTC" if resets_at else ""
        super().__init__(f"{message}{reset}; rerun later, cached samples are kept")
        self.resets_at = resets_at


@dataclass(frozen=True)
class CallScope:
    """What the runner is measuring right now; set per sample task (asyncio copies contexts)."""

    lesson: str
    variant: str
    sample_id: str
    sample_index: int  # position in the selected, seeded prefix
    traceparent: str | None = None


CALL_SCOPE: ContextVar[CallScope | None] = ContextVar("lab_call_scope", default=None)

# The provider session every gateway call made in this context belongs to (OpenCode Go's
# `x-opencode-session`): one per sample, one for prepare, one for warmup.
GATEWAY_SESSION: ContextVar[str | None] = ContextVar("lab_gateway_session", default=None)


class QuotaProbe(Protocol):
    """Reads the provider allowance (OpenCode Go `/v1/usage`); None when it cannot be read."""

    async def __call__(self) -> GoUsage | None: ...


class ChatGateway(Protocol):
    async def complete(self, req: ChatRequest) -> ChatResult: ...


class EmbeddingBackend(Protocol):
    async def embed(self, texts: Sequence[str], *, alias: str) -> EmbedResult: ...


class RerankBackend(Protocol):
    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, alias: str
    ) -> RerankResult: ...


@dataclass(frozen=True)
class ModelInfo:
    alias: str
    litellm_model: str  # e.g. "openai/deepseek-v4.1-flash"
    input_cost_per_token: float | None = None
    output_cost_per_token: float | None = None


@dataclass(frozen=True)
class VectorItem:
    id: str
    vector: Sequence[float]
    text: str = ""
    metadata: Mapping[str, JSON] = field(default_factory=dict)


@dataclass(frozen=True)
class Hit:
    id: str
    score: float
    text: str = ""
    metadata: Mapping[str, JSON] = field(default_factory=dict)


@dataclass(frozen=True)
class KeywordDoc:
    id: str
    text: str
    metadata: Mapping[str, JSON] = field(default_factory=dict)


class VectorStore(Protocol):
    async def upsert(self, items: Sequence[VectorItem]) -> None: ...
    async def search(
        self, vector: Sequence[float], k: int, where: Mapping[str, JSON] | None = None
    ) -> list[Hit]: ...


class VectorStoreFactory(Protocol):
    """`exact=True`: no approximate index, every search scans all rows, so `k` rows (and all
    rows matching `where`) come back. Recall@k over a deep top-k needs it."""

    def __call__(self, name: str, dim: int, *, exact: bool = False) -> VectorStore: ...


class KeywordIndex(Protocol):
    def add(self, docs: Sequence[KeywordDoc]) -> None: ...
    def search(self, query: str, k: int) -> list[Hit]: ...


class SpanHandle(Protocol):
    @property
    def trace_id(self) -> str | None: ...
    def span(
        self, name: str, metadata: Mapping[str, JSON] | None = None
    ) -> AbstractContextManager[SpanHandle]: ...
    def traceparent(self) -> str | None: ...
    def update(
        self, *, output: JSON = None, metadata: Mapping[str, JSON] | None = None
    ) -> None: ...
    def score(self, name: str, value: float | bool) -> None: ...
    def generation(
        self,
        *,
        name: str,
        model: str,
        usage: Usage,
        cost_usd: float | None,
        latency_ms: float,
        ttft_ms: float | None,
        input: JSON,
        output: JSON,
    ) -> None: ...


class Tracer(Protocol):
    def sample_span(
        self,
        *,
        lesson: str,
        variant: str,
        run_id: str,
        sample_id: str,
        mode: str,
        trace_seed: str,
        metadata: Mapping[str, JSON],
        trace_id: str | None = None,
        traced: bool = True,
    ) -> AbstractContextManager[SpanHandle]: ...
    def flush(self) -> None: ...


class TraceReader(Protocol):
    """Read observations back from the tracing backend after a run (EXT-16)."""

    async def observations(self, trace_id: str) -> list[JSON]: ...


class ResultStore(Protocol):
    def cached_sample_ids(self, key: RunKey) -> set[str]: ...
    def append(self, key: RunKey, records: Sequence[SampleRecord]) -> None: ...
    def load(self, key: RunKey) -> tuple[RunManifest, list[SampleRecord]] | None: ...
    def write_manifest(self, key: RunKey, manifest: RunManifest) -> None: ...
    def reset(self, key: RunKey) -> None: ...
    def run_keys(self, lesson_id: str | None = None) -> list[RunKey]: ...
    def artifacts_dir(self, lesson_id: str, name: str) -> Path: ...
    def write_enrichment(self, key: RunKey, version: str, scores: Mapping[str, Scores]) -> None: ...
    def load_enrichment(self, key: RunKey, version: str) -> dict[str, Scores] | None: ...


class SpendLedger(Protocol):
    def append(self, entries: Sequence[SpendEntry]) -> None: ...
    def entries(self) -> list[SpendEntry]: ...


class Clock(Protocol):
    def fork(self) -> None: ...  # give the current task its own timeline (virtual clocks)
    def now(self) -> dt.datetime: ...
    def monotonic_ms(self) -> float: ...
    async def sleep(self, seconds: float) -> None: ...


class GitInfo(Protocol):
    def head_commit(self) -> str | None: ...
    def is_dirty(self) -> bool: ...


class DocumentConverter(Protocol):
    """PDF bytes -> `Conversion`. `engine_id` names the cache directory, so it must change
    whenever the engine's output can."""

    @property
    def engine_id(self) -> str: ...
    async def convert(
        self, data: bytes, *, filename: str, options: ConvertOptions
    ) -> Conversion: ...


class PromptRegistry(Protocol):
    """Create or fetch versioned prompts (EXT-17). `ensure` is idempotent on text."""

    async def ensure(self, name: str, text: str, *, labels: Sequence[str] = ()) -> PromptRef: ...
    async def get(self, name: str, *, label: str) -> PromptRef: ...


class DatasetFetcher(Protocol):
    async def file(self, info: DatasetInfo, filename: str) -> Path: ...


class DatasetSourceBackend(Protocol):
    async def meta(self, info: DatasetInfo) -> SourceMeta: ...
    async def download(
        self, info: DatasetInfo, filename: str, *, offline: bool = False
    ) -> Path: ...


class DatasetLock(Protocol):
    def read(self) -> dict[str, LockEntry]: ...
    def write(self, entries: Mapping[str, LockEntry]) -> None: ...


class TokenCounter(Protocol):
    def count(self, text: str) -> int: ...


class ContractIO(Protocol):
    @property
    def lessons_dir(self) -> Path: ...
    def read_bytes(self, name: str) -> bytes | None: ...
    def write_bytes(self, name: str, data: bytes | None) -> None: ...
    def write_lesson(self, lesson: Lesson) -> str: ...
    def read_lesson(self, lesson_id: str) -> Lesson | None: ...
    def read_catalog(self) -> Catalog: ...
    def write_catalog(self, catalog: Catalog) -> None: ...
    def validate(self, today: dt.date) -> list[Issue]: ...
