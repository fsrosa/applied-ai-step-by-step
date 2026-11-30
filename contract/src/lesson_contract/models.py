"""Lesson contract data model (spec §2). Source of truth for the JSON Schema and TypeScript types.

Field constraints live here; cross-field rules live in `rules.py` and run from the model validators.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    model_validator,
)

from lesson_contract.issues import ContractViolation, errors

type Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$", max_length=64)]

type Level = Literal["beginner", "intermediate", "advanced"]
type MetricFormat = Literal["integer", "decimal", "percent", "duration_ms", "usd"]
type Better = Literal["up", "down"]
type Chapter = Literal["problem", "technique", "tradeoff", "recap"]
type CalloutKind = Literal["insight", "tip", "warning"]
type ChangeOp = Literal["add", "remove", "update"]
type CodeLanguage = Literal["python", "typescript", "json", "yaml", "bash", "sql", "text"]
type EntityKind = Literal[
    "client",
    "human",
    "service",
    "llm",
    "agent",
    "tool",
    "mcp_server",
    "gateway",
    "cache",
    "guardrail",
    "validator",
    "retriever",
    "search_index",
    "vector_db",
    "database",
    "embedder",
    "reranker",
    "processor",
    "ocr",
    "document",
    "dataset",
    "evaluator",
    "observability",
    "checkpointer",
    "queue",
    "generic",
]
type EntityStatus = Literal["idle", "active", "warning", "error", "muted"]
type BadgeTone = Literal["neutral", "info", "good", "warning", "bad"]
type LinkStyle = Literal["solid", "dashed", "muted", "broken"]
type LinkArrow = Literal["end", "both", "none"]
type FlowKind = Literal["request", "response", "error", "event"]
type LessonStatus = Literal["ready", "coming_soon"]


class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_serialization_defaults_required=True,
    )


class Layout(ContractModel):
    cols: int = Field(ge=1, le=12)
    rows: int = Field(ge=1, le=8)


class MetricDef(ContractModel):
    id: Id
    label: str = Field(max_length=24)
    description: str
    format: MetricFormat
    precision: int = Field(ge=0, le=6)
    unit: str | None = None
    better: Better


class Goal(ContractModel):
    text: str
    step: Id


class Callout(ContractModel):
    kind: CalloutKind
    text: str


class Change(ContractModel):
    op: ChangeOp
    text: str = Field(max_length=80)


class CodeSnippet(ContractModel):
    language: CodeLanguage
    source: str
    caption: str | None = None


class Measurement(ContractModel):
    variant: Id
    sample_size: int = Field(ge=1)


class Badge(ContractModel):
    text: str = Field(max_length=24)
    tone: BadgeTone = "neutral"


class Entity(ContractModel):
    id: Id
    kind: EntityKind
    label: str = Field(max_length=24)
    sublabel: str | None = Field(default=None, max_length=32)
    col: int = Field(ge=0)
    row: int = Field(ge=0)
    status: EntityStatus = "idle"
    badges: list[Badge] = Field(default_factory=list, max_length=3)


class Link(ContractModel):
    id: Id
    source: Id
    target: Id
    label: str | None = Field(default=None, max_length=32)
    style: LinkStyle = "solid"
    arrow: LinkArrow = "end"


class Flow(ContractModel):
    id: Id
    path: list[Id] = Field(min_length=2)
    kind: FlowKind = "request"
    label: str | None = Field(default=None, max_length=32)
    payload: str | None = Field(default=None, max_length=120)
    order: int = Field(default=0, ge=0)
    duration_ms: float | None = None


class Group(ContractModel):
    id: Id
    label: str = Field(max_length=32)
    members: list[Id] = Field(min_length=1)


class Scene(ContractModel):
    entities: list[Entity] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    flows: list[Flow] = Field(default_factory=list)
    groups: list[Group] = Field(default_factory=list)


class Step(ContractModel):
    id: Id
    short: str = Field(max_length=20)
    chapter: Chapter
    title: str = Field(max_length=80)
    body: list[str] = Field(min_length=1, max_length=4)
    callout: Callout | None = None
    changes: list[Change] = Field(default_factory=list, max_length=6)
    code: CodeSnippet | None = None
    in_production: list[str] = Field(default_factory=list)
    metrics: dict[str, float | None]
    measurement: Measurement | None = None
    trace_url: str | None = None
    scene: Scene


class ModelRef(ContractModel):
    """A model used in the run: what it did (role) and which upstream model served it (name)."""

    role: str = Field(
        description="What the model did in the lesson, e.g. generator, judge, embedder, reranker."
        " This is the role the lab maps to a gateway alias; the alias itself is not recorded.",
    )
    name: str = Field(
        description="Upstream model id resolved by the LiteLLM gateway (e.g. gpt-6-luna),"
        " not the gateway alias (e.g. chat-small), which is infra-internal and can be remapped.",
    )


class DatasetRef(ContractModel):
    name: str
    url: str
    license: str
    subset: str | None = None
    sample_size: int | None = None
    revision: str | None = Field(
        default=None,
        description="Pinned dataset revision (e.g. Hugging Face commit sha) the run used.",
    )


class Provenance(ContractModel):
    placeholder: bool
    run_date: dt.date
    lab_commit: str = Field(pattern=r"^[0-9a-f]{7,40}$")
    models: list[ModelRef] = Field(min_length=1)
    datasets: list[DatasetRef] = Field(min_length=1)
    notes: str | None = None


def _metric_id(metric: Any) -> Any:
    if isinstance(metric, MetricDef):
        return metric.id
    return metric.get("id") if isinstance(metric, dict) else None


def _ordered(values: dict[str, Any], order: list[Any]) -> dict[str, Any]:
    known = {key: values[key] for key in order if isinstance(key, str) and key in values}
    return known | {key: value for key, value in values.items() if key not in known}


def _with_ordered_metrics(step: Any, order: list[Any]) -> Any:
    if isinstance(step, Step):
        return step.model_copy(update={"metrics": _ordered(step.metrics, order)})
    if isinstance(step, dict) and isinstance(step.get("metrics"), dict):
        return {**step, "metrics": _ordered(step["metrics"], order)}
    return step


def _today(info: ValidationInfo) -> dt.date:
    context: Any = info.context
    if isinstance(context, dict) and isinstance(context.get("today"), dt.date):
        return context["today"]  # type: ignore[no-any-return]
    return dt.date.today()


class Lesson(ContractModel):
    schema_version: Literal[1]
    id: Id
    title: str = Field(min_length=3, max_length=80)
    summary: str = Field(min_length=10, max_length=240)
    level: Level
    minutes: int = Field(ge=1, le=60)
    layout: Layout
    metrics: list[MetricDef] = Field(min_length=1, max_length=8)
    goals: list[Goal] = Field(min_length=1, max_length=6)
    steps: list[Step] = Field(min_length=3, max_length=12)
    provenance: Provenance

    @model_validator(mode="before")
    @classmethod
    def _order_step_metrics(cls, data: Any) -> Any:
        """Canonical form: each step's metric keys follow the declared metric order."""
        if not isinstance(data, dict):
            return data
        metrics, steps = data.get("metrics"), data.get("steps")
        if not isinstance(metrics, list) or not isinstance(steps, list):
            return data
        order = [_metric_id(m) for m in metrics]
        return {**data, "steps": [_with_ordered_metrics(s, order) for s in steps]}

    @model_validator(mode="after")
    def _enforce_lesson_rules(self, info: ValidationInfo) -> Self:
        from lesson_contract.rules import lesson_issues

        issues = errors(lesson_issues(self, _today(info)))
        if issues:
            raise ContractViolation(issues)
        return self


class CatalogEntry(ContractModel):
    id: Id
    title: str = Field(min_length=3, max_length=80)
    summary: str | None = Field(
        default=None,
        max_length=240,
        description="One plain sentence for catalog cards; independent of the lesson file.",
    )
    status: LessonStatus


class Track(ContractModel):
    id: Id
    title: str = Field(max_length=40)
    summary: str | None = None
    lessons: list[CatalogEntry] = Field(min_length=1)


class Catalog(ContractModel):
    schema_version: Literal[1]
    tracks: list[Track] = Field(min_length=1)

    @model_validator(mode="after")
    def _enforce_catalog_rules(self) -> Self:
        from lesson_contract.rules import catalog_issues

        issues = errors(catalog_issues(self))
        if issues:
            raise ContractViolation(issues)
        return self
