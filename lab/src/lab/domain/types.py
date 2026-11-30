"""Frozen records shared by every layer. They are also the on-disk cache format."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from lesson_contract import Measurement, MetricDef, Provenance
from pydantic import BaseModel, ConfigDict, Field, field_validator

type JSON = bool | int | float | str | list[JSON] | dict[str, JSON] | None
type ScoreValue = float | bool | None
type Mode = Literal["live", "replay", "fake"]
type CallKind = Literal["chat", "embed", "rerank"]
type SampleStatus = Literal["ok", "transport_error", "crash"]
type RunStatus = Literal["running", "complete", "aborted"]
type SpendKind = Literal["run", "warmup", "doctor", "prepare", "judge"]
type GatewayErrorKind = Literal[
    "connection", "timeout", "rate_limit", "server", "guardrail", "client"
]

# LiteLLM proxy features, read from top-level body keys (`extra_body` goes to the provider).
PROXY_KEYS = frozenset({"cache", "disable_fallbacks", "guardrails", "metadata", "tags"})

JUDGE_ROLE = "judge"
PREPARE_ROLE = "prepare"
WARMUP_ROLE = "warmup"
OVERHEAD_ROLES = frozenset({JUDGE_ROLE, PREPARE_ROLE, WARMUP_ROLE})


class Record(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- Gateway messages ---------------------------------------------------------------------


class ToolCall(Record):
    id: str
    name: str
    arguments: str  # raw string as the model produced it; parse failures are data


class Message(Record):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None


class ToolSpec(Record):
    name: str
    description: str
    parameters: dict[str, JSON]


class Usage(Record):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_prompt_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            cached_prompt_tokens=self.cached_prompt_tokens + other.cached_prompt_tokens,
            reasoning_tokens=self.reasoning_tokens + other.reasoning_tokens,
        )


class ChatRequest(Record):
    role: str
    alias: str
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...] = ()
    tool_choice: str | None = None
    response_format: JSON = None
    temperature: float = 0.0
    seed: int | None = None
    max_tokens: int | None = None
    extra: dict[str, JSON] = Field(default_factory=dict)
    # OpenCode Go session (`x-opencode-session`). Not part of the request hash: replay matches
    # whatever session the recording had. None: the gateway uses the current `GATEWAY_SESSION`.
    session: str | None = None
    proxy: dict[str, JSON] = Field(default_factory=dict)  # keys in PROXY_KEYS only
    # Covered by the variant's gateway expectations (lesson 8): metadata, not hashed.
    expect: bool = False

    @field_validator("proxy")
    @classmethod
    def _proxy_keys(cls, value: dict[str, JSON]) -> dict[str, JSON]:
        unknown = sorted(set(value) - PROXY_KEYS)
        if unknown:
            allowed = ", ".join(sorted(PROXY_KEYS))
            raise ValueError(f"unknown proxy key(s) {', '.join(unknown)}; allowed: {allowed}")
        return value


class ChatResult(Record):
    content: str | None
    tool_calls: tuple[ToolCall, ...] = ()
    finish_reason: str | None = None
    usage: Usage
    ttft_ms: float | None
    latency_ms: float
    upstream_model: str
    system_fingerprint: str | None = None
    gateway_cost_usd: float | None = None
    cache_hit: bool = False
    attempted_fallbacks: int = 0  # `x-litellm-attempted-fallbacks`
    deployment_id: str | None = None  # `x-litellm-model-id`


class FakeReply(Record):
    """A scripted gateway reply for tests and offline previews (`lab run --fake`)."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    content: str | None = None
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None
    latency_ms: float | None = None
    upstream_model: str | None = None
    cache_hit: bool = False
    attempted_fallbacks: int = 0
    error: Exception | None = None  # raised instead of answering (a TransportError)


class EmbedResult(Record):
    vectors: tuple[tuple[float, ...], ...]
    usage: Usage
    latency_ms: float
    upstream_model: str


class RerankItem(Record):
    index: int
    score: float


class RerankResult(Record):
    items: tuple[RerankItem, ...]
    usage: Usage
    latency_ms: float
    upstream_model: str


# --- Measurement records ------------------------------------------------------------------


class GatewayError(Record):
    """A failed gateway call kept as data (`ctx.try_chat`, lesson 8): an outage or a guardrail
    block is the measurement there, not a transport error."""

    kind: GatewayErrorKind
    status: int | None = None
    message: str  # at most 200 characters
    latency_ms: float


class CallRecord(Record):
    kind: CallKind
    role: str
    alias: str
    upstream_model: str
    usage: Usage
    ttft_ms: float | None = None
    latency_ms: float
    offset_ms: float = 0.0
    finish_reason: str | None = None
    transport_attempts: int = 1
    request_hash: str = ""
    gateway_cost_usd: float | None = None
    cache_hit: bool = False
    covered: bool = False  # under the variant's gateway expectations (E11/E12 exception)
    attempted_fallbacks: int = 0
    deployment_id: str | None = None
    cache_namespace: str | None = None  # `proxy.cache.namespace` the request carried
    error: GatewayError | None = None  # `try_chat` failure kept as data; priced at 0


class SampleRecord(Record):
    sample_id: str
    stratum: str = ""
    dataset: str | None = None  # the sample's dataset when the source has `extra_infos`
    status: SampleStatus
    output: JSON = None
    scores: dict[str, ScoreValue] = Field(default_factory=dict)
    calls: list[CallRecord] = Field(default_factory=list)
    tool_calls: int = 0
    wall_ms: float = 0.0
    excluded_ms: float = 0.0
    error: str | None = None
    trace_id: str | None = None
    # True when a real span was opened (EXT-15). Unsampled samples keep their deterministic
    # `trace_id` for orphan gateway lookups; `mode == "off"` leaves both unset.
    traced: bool = False
    # `ctx.stage` and tool durations in ms, one entry per occurrence, rate-limit waits excluded.
    stages: dict[str, list[float]] = Field(default_factory=dict)


class RunConfig(Record):
    """Everything that changes a measurement. Sample count is deliberately absent."""

    lesson_id: str
    variant_id: str
    variant_version: str
    variant_params: dict[str, JSON] = Field(default_factory=dict)
    roles: dict[str, str]  # role -> gateway alias
    upstreams: dict[str, str]  # alias -> upstream model id
    dataset_revision: str
    sample_seed: int
    stratify: bool
    temperature: float = 0.0
    seed: int | None = None
    max_tokens: int | None = None
    today: dt.date | None = None  # the lesson's reference date, when prompts depend on it
    concurrency: int
    prepare_version: str = "1"
    measurement_version: str = "1"
    # Fields below are additive: `config_hash` leaves them out while they hold their default,
    # so configurations that do not use them keep their hash.
    alias_extras: dict[str, dict[str, JSON]] = Field(default_factory=dict)
    gateway: dict[str, JSON] = Field(default_factory=dict)  # non-default GatewayExpectations
    strata: list[str] | None = None  # the variant runs only these strata
    tracing: dict[str, JSON] = Field(default_factory=dict)  # non-default TracingPolicy
    enrichment_version: str | None = None  # EXT-16; None when the lesson has no enrichment


class RunManifest(Record):
    config: RunConfig
    config_hash: str
    mode: Mode
    lab_commit: str
    dirty: bool
    started_at: dt.datetime
    finished_at: dt.datetime | None = None
    status: RunStatus
    abort_reason: str | None = None
    pricing_version: str
    variant_source_digest: str
    sample_ids: list[str]  # selected sample, in selection order
    # Set when a live run was started inside a provider surcharge window (`--allow-peak`).
    surcharge_window: str | None = None


class RunKey(Record):
    lesson_id: str
    variant_id: str
    config_hash: str


# --- Pricing and budget -------------------------------------------------------------------


class Price(Record):
    input_per_mtok: float
    cached_input_per_mtok: float | None = None
    output_per_mtok: float = 0.0
    list_input_per_mtok: float | None = None
    list_cached_input_per_mtok: float | None = None
    list_output_per_mtok: float | None = None

    def listed(self) -> Price:
        """The undiscounted price (falls back to the billed one where no list price is set)."""
        return Price(
            input_per_mtok=self.list_input_per_mtok or self.input_per_mtok,
            cached_input_per_mtok=self.list_cached_input_per_mtok or self.cached_input_per_mtok,
            output_per_mtok=self.list_output_per_mtok or self.output_per_mtok,
        )


class SurchargeWindow(Record):
    """Hours in which a provider bills `factor` x list (OpenCode Go: DeepSeek, weekdays)."""

    days: str = "mon-fri"  # a range ("mon-fri") or a list ("sat,sun")
    utc: tuple[str, ...]  # "HH:MM-HH:MM", end exclusive
    factor: float
    models: tuple[str, ...] = ()  # upstream ids it applies to; empty = every model

    @field_validator("days")
    @classmethod
    def _days_parse(cls, value: str) -> str:
        weekdays(value)
        return value

    @field_validator("utc")
    @classmethod
    def _spans_parse(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for span in value:
            minute_span(span)
        return value

    def label(self) -> str:
        return f"{self.days} {', '.join(self.utc)} UTC ({self.factor:g}x)"


_DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def weekdays(spec: str) -> frozenset[int]:
    """`"mon-fri"` -> {0..4}; `"sat,sun"` -> {5, 6} (Monday = 0)."""
    out: set[int] = set()
    for part in spec.lower().replace(" ", "").split(","):
        first, _, last = part.partition("-")
        if first not in _DAYS or (last and last not in _DAYS):
            raise ValueError(f"bad day spec '{spec}' (use e.g. 'mon-fri' or 'sat,sun')")
        a, b = _DAYS.index(first), _DAYS.index(last or first)
        out.update(range(a, b + 1) if a <= b else [*range(a, 7), *range(0, b + 1)])
    return frozenset(out)


def minute_span(span: str) -> tuple[int, int]:
    """`"06:00-10:00"` -> (360, 600), minutes of the UTC day, end exclusive."""

    def minutes(hhmm: str) -> int:
        h, _, m = hhmm.partition(":")
        value = int(h) * 60 + int(m or 0)
        if not 0 <= value <= 24 * 60:
            raise ValueError
        return value

    try:
        start, end = (minutes(x) for x in span.split("-"))
    except ValueError:
        raise ValueError(f"bad UTC span '{span}' (use 'HH:MM-HH:MM')") from None
    if end <= start:
        raise ValueError(f"UTC span '{span}' must end after it starts")
    return start, end


class PricingTable(Record):
    version: str
    source: str = ""
    models: dict[str, Price]
    surcharge_windows: list[SurchargeWindow] = Field(default_factory=list)


class BudgetLimits(Record):
    max_usd: float
    total_max_usd: float
    max_tokens: int


class SpendEntry(Record):
    ts: dt.datetime
    lesson: str
    variant: str | None = None
    config_hash: str | None = None
    kind: SpendKind
    mode: Mode
    usd: float
    prompt_tokens: int
    completion_tokens: int
    pricing_version: str


class LineEstimate(Record):
    label: str  # variant id, or "warmup" / "prepare" / "judge"
    samples: int
    prompt_tokens: int
    completion_tokens: int
    usd: float
    list_usd: float | None = None


class BudgetEstimate(Record):
    lines: list[LineEstimate]
    safety_factor: float
    total_usd: float
    total_tokens: int
    list_total_usd: float | None = None


# --- Results handed to build_lesson -------------------------------------------------------


class VariantResult(Record):
    variant_id: str
    sample_size: int
    metrics: dict[str, float | None]
    diagnostics: dict[str, JSON] = Field(default_factory=dict)
    trace_url: str | None = None
    manifest: RunManifest
    records: list[SampleRecord]


class MeasuredStep(Record):
    metrics: dict[str, float | None]
    measurement: Measurement
    trace_url: str | None


class LessonResults(Record):
    lesson_id: str
    variants: dict[str, VariantResult]
    provenance: Provenance
    metrics: list[MetricDef] = Field(default_factory=list)  # the lesson's chips, in order

    def metric(self, metric_id: str) -> MetricDef:
        for m in self.metrics:
            if m.id == metric_id:
                return m
        raise KeyError(f"no metric definition '{metric_id}'")
