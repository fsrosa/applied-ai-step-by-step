"""Public extension API for lesson modules (spec §4). No logic beyond small adapters.

A lesson is a `LessonModule`: a dataset source, variants (one per measured step), a pure
`score`, metric specs, claims and a pure `build_lesson`. See `lab/README.md`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import inspect
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from lesson_contract import Lesson
from pydantic import BaseModel

from lab.domain.aggregate import AggregationContext, MetricSpec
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
from lab.ports import DatasetFetcher

__all__ = [
    "JSON",
    "AggregationContext",
    "CallEstimate",
    "ChatRequest",
    "ChatResult",
    "Claim",
    "DatasetInfo",
    "DatasetSource",
    "FakeReply",
    "FnVariant",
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
    "ToolCall",
    "ToolSpec",
    "Usage",
    "Variant",
    "source_digest",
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


class DatasetSource[S: Sample](Protocol):
    @property
    def info(self) -> DatasetInfo: ...
    async def load(self, fetcher: DatasetFetcher) -> Sequence[S]: ...


@dataclass(frozen=True)
class InlineDataset[S: Sample]:
    """Samples defined in code (tests, demos)."""

    info: DatasetInfo
    samples: tuple[S, ...]

    async def load(self, fetcher: DatasetFetcher) -> Sequence[S]:
        return self.samples


@dataclass(frozen=True)
class CallEstimate:
    """Expected tokens of one call, for `lab estimate`."""

    prompt_tokens: int
    completion_tokens: int
    role: str = "generator"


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
    gateway_features: frozenset[GatewayFeature] = frozenset()
    estimate_fn: Callable[[S], Sequence[CallEstimate]] | None = None

    async def run(self, sample: S, ctx: RunContext, resources: R) -> O:
        return await self.fn(sample, ctx, resources)

    def estimate(self, sample: S) -> Sequence[CallEstimate] | None:
        return self.estimate_fn(sample) if self.estimate_fn else None

    def source(self) -> str:
        return inspect.getsource(self.fn)


def source_digest(variant: Variant[Any, Any, Any]) -> str:
    try:
        text = variant.source()
    except (OSError, TypeError):
        text = f"{type(variant).__module__}.{type(variant).__qualname__}:{variant.id}"
    return hashlib.sha256(text.encode()).hexdigest()[:16]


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
    default_sample: int
    sample_seed: int
    stratify: bool
    variants: Sequence[Variant[S, O, R]]
    score: Callable[[S, O], Scores]  # PURE
    metrics: Sequence[MetricSpec]  # order = chip order
    build_lesson: Callable[[LessonResults], Lesson]  # PURE
    claims: Sequence[Claim] = ()
    prepare: Callable[[PrepareContext, Sequence[S]], Awaitable[R]] | None = None
    prepare_version: str = "1"  # artifacts cache key component
    notes: Sequence[str] = ()  # extra provenance notes (method caveats)
    # Frozen "today" for prompts and validators that depend on the date (part of the config
    # hash). None: variants see the run's start date, so they must not depend on it.
    reference_date: dt.date | None = None
    # Offline previews (`lab run --fake`): plausible replies for the lesson's prompts.
    fake_responder: Callable[[ChatRequest], FakeReply | str] | None = None

    def variant(self, variant_id: str) -> Variant[S, O, R]:
        for v in self.variants:
            if v.id == variant_id:
                return v
        raise KeyError(f"lesson '{self.id}' has no variant '{variant_id}'")


def fixture_path(module_file: str, *parts: str) -> Path:
    """Path relative to a lesson package (for bundled data)."""
    return Path(module_file).parent.joinpath(*parts)
