"""Public extension API for lesson modules (spec §4). No logic beyond small adapters.

A lesson is a `LessonModule`: a dataset source, variants (one per measured step), a pure
`score`, metric specs, claims and a pure `build_lesson`. See `lab/README.md`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import inspect
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from lesson_contract import Lesson
from pydantic import BaseModel

from lab.domain.aggregate import AggregationContext, MetricSpec
from lab.domain.config import ConfigError
from lab.domain.conversion import ConvertOptions
from lab.domain.gateway import NO_EXPECTATIONS, GatewayExpectations
from lab.domain.tracing import DEFAULT_TRACING, TracingPolicy
from lab.domain.types import (
    JSON,
    ChatRequest,
    ChatResult,
    FakeReply,
    LessonResults,
    Message,
    SampleRecord,
    ScoreValue,
    ToolCall,
    ToolSpec,
    Usage,
)
from lab.orchestration.context import PrepareContext, RunContext
from lab.ports import DatasetFetcher, TraceReader

__all__ = [
    "JSON",
    "AggregationContext",
    "CallEstimate",
    "ChatRequest",
    "ChatResult",
    "Claim",
    "DatasetInfo",
    "DatasetSource",
    "DocumentRef",
    "Enrichment",
    "FakeReply",
    "FnVariant",
    "GatewayExpectations",
    "GatewayFeature",
    "InlineDataset",
    "LessonModule",
    "LessonResults",
    "Message",
    "MetricSpec",
    "PrepareContext",
    "RunContext",
    "Sample",
    "SampleRecord",
    "Scores",
    "Slice",
    "ToolCall",
    "ToolSpec",
    "TracingPolicy",
    "Usage",
    "Variant",
    "source_digest",
    "tracing_of",
]

type Scores = Mapping[str, ScoreValue]
type GatewayFeature = Literal["fallback", "cache"]


class Sample(Protocol):
    @property
    def id(self) -> str: ...  # stable across dataset revisions
    @property
    def stratum(self) -> str: ...  # "" when not stratified


@dataclass(frozen=True)
class DatasetInfo:
    name: str  # -> provenance.datasets[].name
    url: str  # https, -> provenance.datasets[].url
    license: str  # SPDX id, verified against source metadata at fetch
    revision: str  # pinned commit/sha; part of the config hash
    subset: str | None = None  # human description, e.g. "simple + multiple (sampled)"
    redistributable: bool = False  # may tiny fixture subsets be committed
    hf_repo: str | None = None  # Hugging Face dataset repo id, when the source is the Hub
    files: tuple[str, ...] = ()  # files the loader reads (repo paths, or URLs for HTTP)
    license_override: str | None = None  # reviewed reason when card metadata disagrees
    # Polite HTTP fetch (non-Hub sources): at least this long between requests, and the
    # User-Agent the host asks for (arXiv: 3 s and a descriptive agent).
    min_interval_s: float = 0.0
    user_agent: str | None = None


class DatasetSource[S: Sample](Protocol):
    @property
    def info(self) -> DatasetInfo: ...
    async def load(self, fetcher: DatasetFetcher) -> Sequence[S]: ...

    # Optional: `extra_infos: Sequence[DatasetInfo]`, further datasets the loader reads (a second
    # population, a corpus of files). Each is admitted, locked and listed in provenance; a sample
    # names its own with an optional `dataset` attribute (default: `info.name`).


def dataset_infos(source: DatasetSource[Any]) -> list[DatasetInfo]:
    """`info` plus the optional `extra_infos`."""
    return [source.info, *getattr(source, "extra_infos", ())]


def sample_dataset(sample: Sample) -> str | None:
    """The sample's dataset name; None means the source's primary `info`."""
    name = getattr(sample, "dataset", None)
    return name if isinstance(name, str) else None


@dataclass(frozen=True)
class InlineDataset[S: Sample]:
    """Samples defined in code (tests, demos)."""

    info: DatasetInfo
    samples: tuple[S, ...]

    async def load(self, fetcher: DatasetFetcher) -> Sequence[S]:
        return self.samples


def expectations_of(
    variant: Variant[Any, Any, Any], demo_aliases: Collection[str] = ()
) -> GatewayExpectations:
    """The variant's expectations; the deprecated `gateway_features` maps `fallback` to every
    demo alias and `cache` to `cache=True`."""
    declared = getattr(variant, "gateway", None)
    if isinstance(declared, GatewayExpectations) and not declared.is_default:
        return declared
    features = frozenset(getattr(variant, "gateway_features", frozenset()))
    if not features:
        return GatewayExpectations()
    return GatewayExpectations(
        fallback_to=frozenset(demo_aliases) if "fallback" in features else frozenset(),
        cache="cache" in features,
    )


def strata_of(variant: Variant[Any, Any, Any]) -> frozenset[str] | None:
    strata = getattr(variant, "strata", None)
    return frozenset(strata) if strata is not None else None


def tracing_of(variant: Variant[Any, Any, Any]) -> TracingPolicy:
    declared = getattr(variant, "tracing", None)
    return declared if isinstance(declared, TracingPolicy) else DEFAULT_TRACING


@dataclass(frozen=True)
class CallEstimate:
    """Expected tokens of one call, for `lab estimate`."""

    prompt_tokens: int
    completion_tokens: int
    role: str = "generator"
    # Of `prompt_tokens`, those expected from the provider's prefix cache (priced at the cached
    # rate). Claim no more than the share a probe run measured; `lab estimate` warns otherwise.
    cached_prompt_tokens: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.cached_prompt_tokens <= self.prompt_tokens:
            raise ValueError(
                f"cached_prompt_tokens ({self.cached_prompt_tokens}) must be within"
                f" [0, prompt_tokens={self.prompt_tokens}]"
            )


class Variant[S: Sample, O: BaseModel, R](Protocol):
    @property
    def id(self) -> str: ...  # contract id; equals Step.measurement.variant
    @property
    def version(self) -> str: ...  # bump on any prompt/logic change -> new config hash
    @property
    def params(self) -> Mapping[str, JSON]: ...  # part of the config hash
    @property
    def output_type(self) -> type[O]: ...
    @property
    def expected_calls(self) -> float: ...  # LLM calls per sample, for the estimate
    @property
    def gateway_features(self) -> frozenset[GatewayFeature]: ...  # lesson 8 only
    def estimate(self, sample: S) -> Sequence[CallEstimate] | None: ...
    def source(self) -> str: ...  # code whose change without a version bump is "stale"

    # Lesson-semantic failures (bad JSON, wrong tool) are RETURNED in the output, not raised.
    # Raising means a crash and blocks export.
    async def run(self, sample: S, ctx: RunContext, resources: R) -> O: ...


@dataclass(frozen=True)
class FnVariant[S: Sample, O: BaseModel, R]:
    """A variant from an async function: `async def run(sample, ctx, resources) -> Output`."""

    id: str
    version: str
    output_type: type[O]
    fn: Callable[[S, RunContext, R], Awaitable[O]]
    params: Mapping[str, JSON] = field(default_factory=dict)
    expected_calls: float = 1.0
    gateway_features: frozenset[GatewayFeature] = frozenset()  # deprecated: use `gateway`
    estimate_fn: Callable[[S], Sequence[CallEstimate]] | None = None
    gateway: GatewayExpectations = NO_EXPECTATIONS
    strata: frozenset[str] | None = None  # None: every stratum; else only samples in these
    tracing: TracingPolicy = field(default_factory=TracingPolicy)

    async def run(self, sample: S, ctx: RunContext, resources: R) -> O:
        return await self.fn(sample, ctx, resources)

    def estimate(self, sample: S) -> Sequence[CallEstimate] | None:
        return self.estimate_fn(sample) if self.estimate_fn else None

    def source(self) -> str:
        return inspect.getsource(self.fn)


def source_digest(variant: Variant[Any, Any, Any], *, extra_files: Sequence[Path] = ()) -> str:
    """Hash of the variant function plus optional lesson package / listed source files."""
    digest = hashlib.sha256()
    try:
        text = variant.source()
    except (OSError, TypeError):
        text = f"{type(variant).__module__}.{type(variant).__qualname__}:{variant.id}"
    digest.update(text.encode())
    for path in sorted(extra_files, key=lambda p: p.as_posix()):
        if path.is_file():
            digest.update(b"\0file:")
            digest.update(path.as_posix().encode())
            digest.update(path.read_bytes())
        elif path.is_dir():
            for file in sorted(path.rglob("*")):
                if not file.is_file() or "__pycache__" in file.parts or file.suffix == ".pyc":
                    continue
                digest.update(b"\0file:")
                digest.update(file.relative_to(path).as_posix().encode())
                digest.update(file.read_bytes())
    return digest.hexdigest()[:16]


@dataclass(frozen=True)
class DocumentRef:
    """One document a lesson converts offline via `lab convert` (EXT-14)."""

    id: str
    info: DatasetInfo
    filename: str
    options: tuple[ConvertOptions, ...] = (ConvertOptions(),)


@dataclass(frozen=True)
class Enrichment:
    """Post-run scores from a TraceReader (EXT-16). Part of RunConfig via `version`."""

    version: str
    variants: frozenset[str]
    run: Callable[[TraceReader, Sequence[SampleRecord]], Awaitable[Mapping[str, Scores]]]
    timeout_s: float = 120.0


@dataclass(frozen=True)
class Slice:
    """A variant's records restricted to some strata, exported as a result of its own (id =
    `step.measurement.variant`). Derived at export from the parent's run: no extra calls."""

    id: str
    parent: str  # a variant id
    strata: frozenset[str]


@dataclass(frozen=True)
class Claim:
    """A qualitative statement the narrative makes; export fails if it does not hold."""

    description: str
    holds: Callable[[LessonResults], bool]


@dataclass(frozen=True)
class LessonModule[S: Sample, O: BaseModel, R]:
    id: str  # catalog/lesson id
    roles: frozenset[str]  # model roles used: {"generator", "embedder", "judge", ...}
    dataset: DatasetSource[S]
    # An int, or per-stratum sizes ({"traffic": 60, "guard_eval": 156}): a seeded prefix of each
    # named stratum, `--sample n` applies per stratum, and `stratify` is then ignored.
    default_sample: int | Mapping[str, int]
    sample_seed: int
    stratify: bool
    variants: Sequence[Variant[S, O, R]]
    score: Callable[[S, O], Scores]  # PURE
    metrics: Sequence[MetricSpec]  # order = chip order
    build_lesson: Callable[[LessonResults], Lesson]  # PURE
    claims: Sequence[Claim] = ()
    prepare: Callable[[PrepareContext, Sequence[S]], Awaitable[R]] | None = None
    prepare_version: str = "1"  # artifacts cache key component
    # Calls `prepare` makes (corpus embeddings), shown as estimate line `prepare`. No samples:
    # prepared artifacts never depend on the selection.
    prepare_estimate: Callable[[], Sequence[CallEstimate]] | None = None
    # Run-long resources (a checkpointer pool, MCP sessions): entered after `prepare` with its
    # result, the yielded value is the variants' `resources`; exited however the run ends.
    # Its time is outside every sample's `wall_ms`.
    lifespan: Callable[[PrepareContext, R], AbstractAsyncContextManager[R]] | None = None
    notes: Sequence[str] = ()  # extra provenance notes (method caveats)
    # Frozen "today" for prompts and validators that depend on the date (part of the config
    # hash). None: variants see the run's start date, so they must not depend on it.
    reference_date: dt.date | None = None
    # Offline previews (`lab run --fake`): plausible replies for the lesson's prompts.
    fake_responder: Callable[[ChatRequest], FakeReply | str] | None = None
    slices: Sequence[Slice] = ()
    # Repo-relative files/dirs whose content is folded into every variant's source digest.
    # The lesson package directory is always included; list only files outside it.
    source_paths: Sequence[str] = ()
    # Documents converted offline (`lab convert`); selection-independent.
    documents: Callable[[DatasetFetcher], Awaitable[Sequence[DocumentRef]]] | None = None
    enrichment: Enrichment | None = None

    def __post_init__(self) -> None:
        variant_ids = {v.id for v in self.variants}
        slice_ids = [s.id for s in self.slices]
        for s in self.slices:
            if s.id in variant_ids:
                raise ConfigError(f"lesson {self.id}: slice '{s.id}' collides with a variant id")
            if s.parent in slice_ids:
                raise ConfigError(f"lesson {self.id}: slice '{s.id}' slices a slice ({s.parent})")
            if s.parent not in variant_ids:
                raise ConfigError(f"lesson {self.id}: slice '{s.id}' has no variant '{s.parent}'")
            if not s.strata:
                raise ConfigError(f"lesson {self.id}: slice '{s.id}' names no strata")
        if len(set(slice_ids)) != len(slice_ids):
            raise ConfigError(f"lesson {self.id}: duplicate slice ids")
        if isinstance(self.default_sample, Mapping):
            for v in self.variants:
                unknown = sorted((strata_of(v) or frozenset()) - set(self.default_sample))
                if unknown:
                    raise ConfigError(
                        f"lesson {self.id}: variant '{v.id}' runs on strata outside"
                        f" default_sample: {', '.join(unknown)}"
                    )
        names = [i.name for i in dataset_infos(self.dataset)]
        if len(set(names)) != len(names):
            raise ConfigError(f"lesson {self.id}: dataset names must be unique: {names}")

    def variant(self, variant_id: str) -> Variant[S, O, R]:
        for v in self.variants:
            if v.id == variant_id:
                return v
        raise KeyError(f"lesson '{self.id}' has no variant '{variant_id}'")


def lesson_source_files(
    lesson: LessonModule[Any, Any, Any], *, repo_root: Path | None = None
) -> list[Path]:
    """Lesson package directory (always) plus `source_paths` (repo-relative when given)."""
    files: list[Path] = []
    package = _lesson_package_dir(lesson)
    if package is not None:
        files.append(package)
    root = repo_root or Path.cwd()
    for rel in lesson.source_paths:
        files.append(root / rel)
    return files


def _lesson_package_dir(lesson: LessonModule[Any, Any, Any]) -> Path | None:
    for variant in lesson.variants:
        fn = getattr(variant, "fn", None)
        if fn is None:
            continue
        module = inspect.getmodule(fn)
        file = getattr(module, "__file__", None) if module is not None else None
        if isinstance(file, str):
            return Path(file).resolve().parent
    return None


def fixture_path(module_file: str, *parts: str) -> Path:
    """Path relative to a lesson package (for bundled data)."""
    return Path(module_file).parent.joinpath(*parts)
