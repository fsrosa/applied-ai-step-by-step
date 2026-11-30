"""Dependencies the orchestration needs, and the per-variant run plan shared by run, estimate,
export, list and report."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lab.adapters.fake_gateway import FakeReranker, HashEmbedder
from lab.adapters.langfuse_tracer import NoopTracer
from lab.domain.config import ConfigError, LabConfig, ModelsConfig
from lab.domain.gateway import NO_EXPECTATIONS, GatewayExpectations
from lab.domain.hashing import config_hash
from lab.domain.types import Mode, PricingTable, RunConfig, RunKey
from lab.lesson_api import (
    LessonModule,
    Variant,
    expectations_of,
    lesson_source_files,
    source_digest,
    strata_of,
    tracing_of,
)
from lab.ports import (
    ChatGateway,
    Clock,
    DatasetFetcher,
    EmbeddingBackend,
    GitInfo,
    KeywordIndex,
    PromptRegistry,
    QuotaProbe,
    RerankBackend,
    ResultStore,
    SpendLedger,
    TokenCounter,
    Tracer,
    TraceReader,
    VectorStore,
    VectorStoreFactory,
)

MEASUREMENT_VERSION = "1"

__all__ = ["ConfigError", "Deps", "VariantPlan", "lesson_roles", "plan_variants"]


def _memory_store(name: str, dim: int, *, exact: bool = False) -> VectorStore:
    from lab.adapters.memory_store import InMemoryVectorStore

    return InMemoryVectorStore(dim)


def _bm25(
    *, k1: float = 1.5, b: float = 0.75, tokenizer: Callable[[str], list[str]] | None = None
) -> KeywordIndex:
    from lab.adapters.bm25_index import Bm25Index

    return Bm25Index(k1=k1, b=b, tokenizer=tokenizer)


@dataclass
class Deps:
    gateway: ChatGateway
    store: ResultStore
    ledger: SpendLedger
    fetcher: DatasetFetcher
    clock: Clock
    git: GitInfo
    counter: TokenCounter
    models: ModelsConfig
    lab: LabConfig
    pricing: PricingTable
    mode: Mode
    embeddings: EmbeddingBackend | None = None
    reranker: RerankBackend | None = None
    tracer: Tracer = field(default_factory=NoopTracer)
    vector_store: VectorStoreFactory = _memory_store
    keyword_index: Callable[..., KeywordIndex] = _bm25
    run_lock: Callable[[], AbstractContextManager[None]] = nullcontext
    # live mode: alias -> upstream id as the gateway reports it (already normalised)
    resolve_upstreams: Callable[[set[str]], Awaitable[dict[str, str]]] | None = None
    langfuse_public_url: str | None = None
    langfuse_project_id: str | None = None
    # live mode: the provider allowance (OpenCode Go `/v1/usage`), checked before a run starts
    quota: QuotaProbe | None = None
    # live mode: the lab Postgres (`PGVECTOR_URL`); None in fake and replay
    postgres_url: str | None = None
    prompts: PromptRegistry | None = None
    traces: TraceReader | None = None
    repo_root: Path | None = None  # for source_paths resolution

    @staticmethod
    def fakes(upstreams: dict[str, str]) -> tuple[HashEmbedder, FakeReranker]:
        return HashEmbedder(upstreams), FakeReranker(upstreams)


@dataclass(frozen=True)
class VariantPlan:
    variant: Variant[Any, Any, Any]
    config: RunConfig
    key: RunKey
    digest: str
    expectations: GatewayExpectations = NO_EXPECTATIONS
    strata: frozenset[str] | None = None


def lesson_roles(lesson: LessonModule[Any, Any, Any], models: ModelsConfig) -> dict[str, str]:
    try:
        return models.roles_for(lesson.id, lesson.roles)
    except KeyError as exc:
        raise ConfigError(str(exc)) from exc


def plan_variants(
    lesson: LessonModule[Any, Any, Any],
    deps: Deps,
    *,
    variant_ids: list[str] | None = None,
    concurrency: int | None = None,
) -> list[VariantPlan]:
    """Current configuration and cache key of each variant. Upstreams come from models.toml;
    a live run verifies them against the gateway before measuring."""
    roles = lesson_roles(lesson, deps.models)
    try:
        upstreams = deps.models.expected_upstreams(set(roles.values()))
    except KeyError as exc:
        raise ConfigError(str(exc)) from exc
    wanted = variant_ids or [v.id for v in lesson.variants]
    unknown = sorted(set(wanted) - {v.id for v in lesson.variants})
    if unknown:
        raise ConfigError(f"unknown variant(s) for {lesson.id}: {', '.join(unknown)}")
    extra_files = lesson_source_files(lesson, repo_root=deps.repo_root)
    enrichment = lesson.enrichment
    plans: list[VariantPlan] = []
    for variant in lesson.variants:
        if variant.id not in wanted:
            continue
        expectations = expectations_of(variant, deps.models.gateway_demo.aliases)
        strata = strata_of(variant)
        tracing = tracing_of(variant)
        try:
            variant_upstreams = upstreams | deps.models.expected_upstreams(
                set(expectations.fallback_to)
            )
        except KeyError as exc:
            raise ConfigError(f"{variant.id} fallback_to: {exc}") from exc
        enrichment_version = (
            enrichment.version
            if enrichment is not None and variant.id in enrichment.variants
            else None
        )
        config = RunConfig(
            lesson_id=lesson.id,
            variant_id=variant.id,
            variant_version=variant.version,
            variant_params=dict(variant.params),
            roles=roles,
            upstreams=variant_upstreams,
            dataset_revision=lesson.dataset.info.revision,
            sample_seed=lesson.sample_seed,
            stratify=lesson.stratify,
            temperature=0.0,
            seed=lesson.sample_seed,
            max_tokens=deps.lab.max_completion_tokens,
            today=lesson.reference_date,
            concurrency=concurrency or deps.lab.concurrency,
            prepare_version=lesson.prepare_version,
            measurement_version=MEASUREMENT_VERSION,
            alias_extras=deps.models.alias_extras(set(roles.values())),
            gateway=expectations.config(),
            strata=sorted(strata) if strata is not None else None,
            tracing=tracing.config(),
            enrichment_version=enrichment_version,
        )
        h = config_hash(config)
        plans.append(
            VariantPlan(
                variant=variant,
                config=config,
                key=RunKey(lesson_id=lesson.id, variant_id=variant.id, config_hash=h),
                digest=source_digest(variant, extra_files=extra_files),
                expectations=expectations,
                strata=strata,
            )
        )
    return plans
