"""Composition root: builds `Deps` for each mode from `Settings` (used by the CLI and tests).

fake    FakeGateway + the lesson's fake_responder on a virtual clock; the ledger is read only.
replay  recorded cassettes on a virtual clock; the ledger is read only; a miss aborts the run.
live    the LiteLLM gateway; spend goes to `lab/spend.jsonl`; Langfuse when configured.
export  no gateway at all: export and report never call the network.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import httpx

from lab.adapters.clock import SystemClock, VirtualClock
from lab.adapters.contract_io import FsContractIO
from lab.adapters.dataset_lock import TomlDatasetLock
from lab.adapters.fake_gateway import FakeGateway, FakeReranker, HashEmbedder
from lab.adapters.git import GitCli
from lab.adapters.hf_dataset import DatasetSources
from lab.adapters.langfuse_reader import FakeTraceReader, LangfuseTraceReader
from lab.adapters.langfuse_tracer import LangfuseTracer, NoopTracer
from lab.adapters.litellm_gateway import LiteLLMGateway, TeiReranker
from lab.adapters.opencode_usage import OpenCodeUsage
from lab.adapters.prompt_registry import InMemoryPromptRegistry, LangfusePromptRegistry
from lab.adapters.replay_gateway import CassetteStore, RecordingGateway, ReplayGateway
from lab.adapters.result_store import FsResultStore
from lab.adapters.settings import Settings
from lab.adapters.spend_ledger import JsonlSpendLedger, ReadOnlyLedger, run_lock
from lab.adapters.tokens import CharCounter, TiktokenCounter
from lab.domain.types import ChatRequest, ChatResult, Mode
from lab.lesson_api import LessonModule
from lab.orchestration.datasets import VerifiedFetcher
from lab.orchestration.deps import ConfigError, Deps
from lab.ports import Tracer, VectorStore


class NoNetworkGateway:
    """Export, report and estimate run against the cache only."""

    async def complete(self, req: ChatRequest) -> ChatResult:
        raise RuntimeError("this command never calls the gateway")


@dataclass(frozen=True)
class Overrides:
    """CLI-level path overrides (tests point everything at a temp directory)."""

    lessons_dir: Path | None = None
    cache_dir: Path | None = None
    ledger: Path | None = None

    def lessons(self, s: Settings) -> Path:
        return self.lessons_dir or s.paths.lessons

    def cache(self, s: Settings) -> Path:
        return self.cache_dir or s.paths.cache

    def ledger_path(self, s: Settings) -> Path:
        return self.ledger or s.paths.ledger


def upstreams(s: Settings) -> dict[str, str]:
    return {a: c.expected_upstream for a, c in s.models.aliases.items()}


def _lock(path: Path) -> Callable[[], AbstractContextManager[None]]:
    return partial(run_lock, path)


def _fetcher(s: Settings, o: Overrides) -> VerifiedFetcher:
    sources = DatasetSources(o.cache(s) / "datasets", s.env.hf_token)
    return VerifiedFetcher(sources, TomlDatasetLock(s.paths.datasets_lock))


def contract_io(s: Settings, o: Overrides) -> FsContractIO:
    return FsContractIO(o.lessons(s))


def _prompts(s: Settings, mode: Mode) -> InMemoryPromptRegistry | LangfusePromptRegistry:
    e = s.env
    if mode == "live" and e.langfuse_configured:
        return LangfusePromptRegistry(
            public_key=e.langfuse_public_key,
            secret_key=e.langfuse_secret_key,
            base_url=e.langfuse_base_url or e.langfuse_host or "",
        )
    return InMemoryPromptRegistry()


def _traces(s: Settings, mode: Mode) -> FakeTraceReader | LangfuseTraceReader | None:
    e = s.env
    if mode != "live":
        return FakeTraceReader()
    if e.langfuse_public_key and e.langfuse_secret_key and (e.langfuse_base_url or e.langfuse_host):
        return LangfuseTraceReader(
            public_key=e.langfuse_public_key,
            secret_key=e.langfuse_secret_key,
            base_url=e.langfuse_base_url or e.langfuse_host or "",
            clock=SystemClock(),
        )
    return None


def _base(s: Settings, o: Overrides, mode: Mode, **kw: Any) -> Deps:
    cache = o.cache(s)
    ledger = JsonlSpendLedger(o.ledger_path(s))
    return Deps(
        store=FsResultStore(cache),
        ledger=ledger if mode == "live" else ReadOnlyLedger(ledger),
        fetcher=_fetcher(s, o),
        git=GitCli(s.paths.repo),
        models=s.models,
        lab=s.lab,
        pricing=s.pricing,
        mode=mode,
        run_lock=_lock(cache / "run.lock"),
        langfuse_public_url=s.env.langfuse_public_url,
        langfuse_project_id=s.env.langfuse_init_project_id,
        prompts=kw.pop("prompts", _prompts(s, mode)),
        traces=kw.pop("traces", _traces(s, mode)),
        repo_root=s.paths.repo,
        **kw,
    )


def offline_deps(s: Settings, o: Overrides, mode: Mode = "live") -> Deps:
    """For export, report and estimate: the cache only (`mode` is the run being estimated)."""
    return _base(
        s, o, mode, gateway=NoNetworkGateway(), clock=SystemClock(), counter=TiktokenCounter()
    )


def fake_deps(s: Settings, o: Overrides, lesson: LessonModule[Any, Any, Any]) -> Deps:
    clock = VirtualClock()
    ups = upstreams(s)
    gateway = FakeGateway(ups, responder=lesson.fake_responder, clock=clock)
    return _base(
        s,
        o,
        "fake",
        gateway=gateway,
        traces=FakeTraceReader(source=gateway.traces),
        clock=clock,
        counter=CharCounter(),
        embeddings=HashEmbedder(ups),
        reranker=FakeReranker(ups),
    )


def replay_deps(s: Settings, o: Overrides, lesson: LessonModule[Any, Any, Any]) -> Deps:
    clock = VirtualClock()
    replay = ReplayGateway(CassetteStore(s.paths.cassettes, lesson.id), clock)
    return _base(
        s,
        o,
        "replay",
        gateway=replay,
        clock=clock,
        counter=CharCounter(),
        embeddings=replay,
        reranker=replay,
    )


def quota(s: Settings, http: httpx.AsyncClient | None = None) -> OpenCodeUsage | None:
    """The OpenCode Go allowance probe; None without `OPENCODE_API_KEY`."""
    return OpenCodeUsage(s.env.opencode_api_key, http=http) if s.env.opencode_api_key else None


def gateway(s: Settings, http: httpx.AsyncClient | None = None) -> LiteLLMGateway:
    if not s.env.litellm_base_url or not s.env.litellm_master_key:
        raise ConfigError("LITELLM_BASE_URL and LITELLM_MASTER_KEY must be set for live runs")
    return LiteLLMGateway(
        base_url=s.env.litellm_base_url,
        api_key=s.env.litellm_master_key,
        clock=SystemClock(),
        timeout_s=s.lab.timeout_s,
        upstreams=upstreams(s),
        dimensions={a: c.dimensions for a, c in s.models.aliases.items() if c.dimensions},
        http_client=http,
        quota=quota(s, http),
    )


def tracer(s: Settings) -> Tracer:
    e = s.env
    if e.langfuse_public_key and e.langfuse_secret_key and (e.langfuse_base_url or e.langfuse_host):
        return LangfuseTracer(
            public_key=e.langfuse_public_key,
            secret_key=e.langfuse_secret_key,
            base_url=e.langfuse_base_url or e.langfuse_host or "",
        )
    return NoopTracer()


def _pg_store(url: str, name: str, dim: int, *, exact: bool = False) -> VectorStore:
    from lab.adapters.pgvector_store import PgVectorStore

    return PgVectorStore(url, name, dim, exact=exact)


def live_deps(
    s: Settings,
    o: Overrides,
    lesson: LessonModule[Any, Any, Any],
    *,
    record_cassettes: bool = False,
    http: httpx.AsyncClient | None = None,
) -> Deps:
    gw = gateway(s, http)
    reranker: Any = gw
    if s.lab.rerank_provider == "tei":
        if not s.env.tei_rerank_url:
            raise ConfigError("rerank_provider = tei needs TEI_RERANK_URL")
        reranker = TeiReranker(
            base_url=s.env.tei_rerank_url,
            model=s.models.aliases["rerank"].expected_upstream,
            clock=SystemClock(),
            timeout_s=s.lab.timeout_s,
            http_client=http,
        )
    elif s.lab.rerank_provider == "none":
        reranker = None
    chat: Any = gw
    embeddings: Any = gw
    if record_cassettes:
        recorder = RecordingGateway(
            CassetteStore(s.paths.cassettes, lesson.id),
            gw,
            embedder=gw,
            reranker=reranker,
            samples_per_variant=s.lab.cassette_samples_per_variant,
        )
        chat = embeddings = recorder
        reranker = recorder if reranker is not None else None
    extra: dict[str, Any] = {}
    if s.env.pgvector_url:
        extra["vector_store"] = partial(_pg_store, s.env.pgvector_url)
        extra["postgres_url"] = s.env.pgvector_url
    return _base(
        s,
        o,
        "live",
        gateway=chat,
        clock=SystemClock(),
        counter=TiktokenCounter(),
        embeddings=embeddings,
        reranker=reranker,
        tracer=tracer(s),
        resolve_upstreams=gw.resolve_upstreams,
        quota=quota(s, http),
        **extra,
    )
