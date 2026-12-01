"""What a variant sees while it runs, and the metered path every paid call goes through."""

from __future__ import annotations

import asyncio
import datetime as dt
import math
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Literal

from lab.domain.budget import Abort, budget_decision
from lab.domain.config import ConfigError, ModelsConfig
from lab.domain.cost import PricingMissingError, call_cost, price_of
from lab.domain.gateway import (
    MESSAGE_LIMIT,
    NO_EXPECTATIONS,
    GatewayExpectations,
    cache_namespace,
    classify_gateway_error,
    requested_namespace,
)
from lab.domain.hashing import request_hash
from lab.domain.types import (
    JSON,
    JUDGE_ROLE,
    OVERHEAD_ROLES,
    BudgetLimits,
    CallKind,
    CallRecord,
    ChatRequest,
    ChatResult,
    EmbedResult,
    GatewayError,
    Message,
    Mode,
    PricingTable,
    RerankResult,
    SpendEntry,
    SpendKind,
    ToolSpec,
    Usage,
)
from lab.orchestration.retry import Attempted, RetryPolicy, TransportExhaustedError, with_retries
from lab.ports import (
    CALL_SCOPE,
    ChatGateway,
    Clock,
    DatasetFetcher,
    EmbeddingBackend,
    FatalGatewayError,
    GatewayHttpError,
    KeywordIndex,
    PromptRegistry,
    RerankBackend,
    SpanHandle,
    SpendLedger,
    TransportError,
    VectorStoreFactory,
)

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

    from lab.adapters.converters import CachedConverter
    from lab.adapters.prompt_registry import PromptRef


TOOL_STAGE = "tool"

# The innermost open `ctx.stage` span of this task; lab-emitted generations attach to it.
_STAGE_SPAN: ContextVar[SpanHandle | None] = ContextVar("lab_stage_span", default=None)


class BudgetExceededError(Exception):
    def __init__(self, abort: Abort) -> None:
        super().__init__(abort.reason)
        self.abort = abort


class BudgetTracker:
    """Shared by every metered call of a run. Refuses a call once it would cross a cap and
    writes each paid batch to the spend ledger (a no-op ledger in fake and replay modes)."""

    def __init__(
        self,
        *,
        limits: BudgetLimits,
        ledger: SpendLedger,
        pricing: PricingTable,
        lesson_id: str,
        mode: Mode,
        clock: Clock,
    ) -> None:
        self.limits = limits
        self.ledger = ledger
        self.pricing = pricing
        self.lesson_id = lesson_id
        self.mode = mode
        self.clock = clock
        self.ledger_total_at_start = math.fsum(e.usd for e in ledger.entries())
        self.run_spent = 0.0
        self.run_tokens = 0
        self.calls = 0
        self.stopped: Abort | None = None

    @property
    def ledger_total(self) -> float:
        return self.ledger_total_at_start + self.run_spent

    def check(self) -> None:
        """Before a call: the next call is assumed to cost the mean of the calls so far."""
        if self.stopped is not None:
            raise BudgetExceededError(self.stopped)
        mean_usd = self.run_spent / self.calls if self.calls else 0.0
        mean_tokens = self.run_tokens // self.calls if self.calls else 0
        decision = budget_decision(
            mean_usd,
            self.run_spent,
            self.ledger_total_at_start,
            self.limits,
            tokens=mean_tokens,
            run_tokens=self.run_tokens,
        )
        if isinstance(decision, Abort):
            self.stopped = decision
            raise BudgetExceededError(decision)

    def stop(self, abort: Abort) -> None:
        self.stopped = self.stopped or abort

    def price(self, model: str, usage: Usage, fallback_model: str | None = None) -> float:
        try:
            return call_cost(usage, price_of(self.pricing, model))
        except PricingMissingError:
            if fallback_model is None:
                raise
            return call_cost(usage, price_of(self.pricing, fallback_model))

    def charge(self, usd: float, tokens: int) -> None:
        self.run_spent += usd
        self.run_tokens += tokens
        self.calls += 1

    def ledger_batch(
        self,
        calls: Sequence[CallRecord],
        *,
        kind: SpendKind,
        variant: str | None,
        config_hash: str | None,
        costs: Sequence[float],
    ) -> None:
        if not calls:
            return
        groups: dict[SpendKind, list[tuple[CallRecord, float]]] = {}
        for c, usd in zip(calls, costs, strict=True):
            k: SpendKind = "judge" if c.role == JUDGE_ROLE and kind == "run" else kind
            groups.setdefault(k, []).append((c, usd))
        self.ledger.append(
            [
                SpendEntry(
                    ts=self.clock.now(),
                    lesson=self.lesson_id,
                    variant=variant,
                    config_hash=config_hash,
                    kind=k,
                    mode=self.mode,
                    usd=math.fsum(usd for _, usd in items),
                    prompt_tokens=sum(c.usage.prompt_tokens for c, _ in items),
                    completion_tokens=sum(c.usage.completion_tokens for c, _ in items),
                    pricing_version=self.pricing.version,
                )
                for k, items in groups.items()
            ]
        )


class RateLimiter:
    """Per-alias request pacing from `rpm` in models.toml."""

    def __init__(self, models: ModelsConfig, clock: Clock) -> None:
        self._interval_ms = {
            alias: 60_000 / cfg.rpm for alias, cfg in models.aliases.items() if cfg.rpm
        }
        self._next: dict[str, float] = {}
        self._clock = clock
        self._lock = asyncio.Lock()

    async def acquire(self, alias: str) -> float:
        """Waits for the alias's next slot; returns the milliseconds waited."""
        interval = self._interval_ms.get(alias)
        if interval is None:
            return 0.0
        async with self._lock:
            now = self._clock.monotonic_ms()
            slot = max(now, self._next.get(alias, now))
            self._next[alias] = slot + interval
        wait = slot - now
        if wait > 0:
            await self._clock.sleep(wait / 1000)
        return wait


@dataclass
class SampleRecorder:
    """Collects the calls of one (variant, sample) work item."""

    started_ms: float
    calls: list[CallRecord] = field(default_factory=list)
    costs: list[float] = field(default_factory=list)
    tool_calls: int = 0
    excluded_ms: float = 0.0
    stages: dict[str, list[float]] = field(default_factory=dict)
    unmeasured: Literal["no", "inside", "after"] = "no"
    # Set by the meters even if lesson code swallows the exception.
    refused: bool = False
    transport_failed: str | None = None

    def mark(self, now_ms: float) -> tuple[float, float]:
        return now_ms, self.excluded_ms

    def elapsed(self, mark: tuple[float, float], now_ms: float) -> float:
        """Time since `mark`, minus the time excluded meanwhile (rate-limit waits, retries)."""
        started, excluded = mark
        return max(0.0, now_ms - started - (self.excluded_ms - excluded))

    def add_stage(self, name: str, ms: float) -> None:
        self.stages.setdefault(name, []).append(round(ms, 3))


@dataclass(frozen=True)
class Metering:
    """Everything shared by the metered wrappers of one run."""

    budget: BudgetTracker
    limiter: RateLimiter
    retry: RetryPolicy
    clock: Clock
    rng: random.Random
    models: ModelsConfig
    span: SpanHandle | None = None
    generations_from_lab: bool = False


class _Meter:
    def __init__(
        self, metering: Metering, recorder: SampleRecorder | None, kind: SpendKind
    ) -> None:
        self._m = metering
        self._recorder = recorder
        self._kind = kind

    def _record(self, record: CallRecord, usd: float) -> None:
        budget = self._m.budget
        budget.charge(usd, record.usage.total_tokens)
        if self._recorder is not None:
            self._recorder.calls.append(record)
            self._recorder.costs.append(usd)
        else:
            budget.ledger_batch(
                [record], kind=self._kind, variant=None, config_hash=None, costs=[usd]
            )

    def _offset(self, started: float) -> float:
        """Call start relative to the sample start, in the latency frame (excluded time out)."""
        if self._recorder is None:
            return 0.0
        return started - self._recorder.started_ms - self._recorder.excluded_ms

    async def _guarded[T](self, call: Callable[[], Awaitable[T]]) -> T:
        try:
            self._m.budget.check()
            return await call()
        except BudgetExceededError:
            if self._recorder is not None:
                self._recorder.refused = True
            raise
        except TransportExhaustedError as exc:
            if self._recorder is not None:
                self._recorder.transport_failed = str(exc)
            raise

    def _exclude(self, ms: float) -> None:
        if self._recorder is not None:
            self._recorder.excluded_ms += ms

    def _allow(self, role: str) -> None:
        """Inside and after `ctx.unmeasured()` only overhead roles (the judge) may call, so the
        block cannot hide pipeline time."""
        r = self._recorder
        if r is None or r.unmeasured == "no" or role in OVERHEAD_ROLES:
            return
        where = "inside" if r.unmeasured == "inside" else "after"
        raise ConfigError(
            f"a '{role}' call {where} ctx.unmeasured(): only {', '.join(sorted(OVERHEAD_ROLES))}"
            " may call there, and the block must be the variant's last step"
        )

    def _expected(self, alias: str) -> str | None:
        cfg = self._m.models.aliases.get(alias)
        return cfg.expected_upstream if cfg else None

    def _record_simple(
        self,
        kind: CallKind,
        role: str,
        alias: str,
        model: str,
        usage: Usage,
        latency_ms: float,
        offset: float,
        attempts: int,
    ) -> None:
        record = CallRecord(
            kind=kind,
            role=role,
            alias=alias,
            upstream_model=model,
            usage=usage,
            latency_ms=latency_ms,
            offset_ms=offset,
            transport_attempts=attempts,
        )
        self._record(record, self._m.budget.price(model, usage, self._expected(alias)))


class MeteredGateway(_Meter):
    """Times, prices, records and ledgers each chat call; retries transport errors with the
    failed time excluded from latency; refuses calls once a budget cap would be crossed."""

    def __init__(
        self,
        inner: ChatGateway,
        metering: Metering,
        recorder: SampleRecorder | None,
        kind: SpendKind = "run",
    ) -> None:
        super().__init__(metering, recorder, kind)
        self._inner = inner

    async def complete(self, req: ChatRequest) -> ChatResult:
        self._allow(req.role)
        return await self._guarded(lambda: self._complete(req))

    async def _complete(self, req: ChatRequest) -> ChatResult:
        self._exclude(await self._m.limiter.acquire(req.alias))
        offset = self._offset(self._m.clock.monotonic_ms())
        attempted = await self._call(req)
        self._exclude(attempted.excluded_ms)
        self._record_chat(req, attempted.value, offset, attempted.attempts)
        return attempted.value

    async def try_complete(self, req: ChatRequest) -> ChatResult | GatewayError:
        """One attempt, no lab retries; a failed call is recorded and returned as data."""
        self._allow(req.role)
        return await self._guarded(lambda: self._try_complete(req))

    async def _try_complete(self, req: ChatRequest) -> ChatResult | GatewayError:
        self._exclude(await self._m.limiter.acquire(req.alias))
        started = self._m.clock.monotonic_ms()
        offset = self._offset(started)
        try:
            result = await self._inner.complete(req)
        except FatalGatewayError:
            raise
        except (TransportError, GatewayHttpError) as exc:
            if isinstance(exc, TransportError):
                kind = classify_gateway_error(exc.status, str(exc), timeout=exc.timeout)
            else:
                kind = classify_gateway_error(exc.status, exc.body)
            error = GatewayError(
                kind=kind,
                status=exc.status,
                message=str(exc)[:MESSAGE_LIMIT],
                latency_ms=round(self._m.clock.monotonic_ms() - started, 3),
            )
        else:
            self._record_chat(req, result, offset, 1)
            return result
        record = CallRecord(
            kind="chat",
            role=req.role,
            alias=req.alias,
            upstream_model=self._expected(req.alias) or req.alias,
            usage=Usage(),
            latency_ms=error.latency_ms,
            offset_ms=offset,
            request_hash=request_hash(req),
            covered=req.expect,
            cache_namespace=requested_namespace(req.proxy),
            error=error,
        )
        self._record(record, 0.0)
        return error

    def _record_chat(
        self, req: ChatRequest, result: ChatResult, offset: float, attempts: int
    ) -> None:
        record = CallRecord(
            kind="chat",
            role=req.role,
            alias=req.alias,
            upstream_model=result.upstream_model,
            usage=result.usage,
            ttft_ms=result.ttft_ms,
            latency_ms=result.latency_ms,
            offset_ms=offset,
            finish_reason=result.finish_reason,
            transport_attempts=attempts,
            request_hash=request_hash(req),
            gateway_cost_usd=result.gateway_cost_usd,
            cache_hit=result.cache_hit,
            covered=req.expect,
            attempted_fallbacks=result.attempted_fallbacks,
            deployment_id=result.deployment_id,
            cache_namespace=requested_namespace(req.proxy),
        )
        # A cache hit costs nothing; its echoed usage stays on the record for diagnostics.
        usd = (
            0.0
            if result.cache_hit
            else self._m.budget.price(
                result.upstream_model, result.usage, self._expected(req.alias)
            )
        )
        self._record(record, usd)
        span = _STAGE_SPAN.get() or self._m.span
        if self._m.generations_from_lab and span is not None:
            span.generation(
                name=f"{req.role}:{req.alias}",
                model=result.upstream_model,
                usage=result.usage,
                cost_usd=usd,
                latency_ms=result.latency_ms,
                ttft_ms=result.ttft_ms,
                input=[m.model_dump(mode="json") for m in req.messages],
                output=result.content,
            )

    async def _call(self, req: ChatRequest) -> Attempted[ChatResult]:
        return await with_retries(
            lambda: self._inner.complete(req), self._m.retry, self._m.clock, self._m.rng
        )


class MeteredEmbedder(_Meter):
    def __init__(
        self,
        inner: EmbeddingBackend,
        metering: Metering,
        recorder: SampleRecorder | None,
        roles: Mapping[str, str],
        kind: SpendKind = "run",
    ) -> None:
        super().__init__(metering, recorder, kind)
        self._inner = inner
        self._roles = roles

    async def embed(self, texts: Sequence[str], *, role: str = "embedder") -> EmbedResult:
        self._allow(role)
        return await self._guarded(lambda: self._embed(texts, role))

    async def _embed(self, texts: Sequence[str], role: str) -> EmbedResult:
        alias = self._roles[role]
        self._exclude(await self._m.limiter.acquire(alias))
        offset = self._offset(self._m.clock.monotonic_ms())

        async def call() -> EmbedResult:
            return await self._inner.embed(texts, alias=alias)

        attempted = await with_retries(call, self._m.retry, self._m.clock, self._m.rng)
        self._exclude(attempted.excluded_ms)
        result = attempted.value
        self._record_simple(
            "embed",
            role,
            alias,
            result.upstream_model,
            result.usage,
            result.latency_ms,
            offset,
            attempted.attempts,
        )
        return result


class MeteredReranker(_Meter):
    def __init__(
        self,
        inner: RerankBackend,
        metering: Metering,
        recorder: SampleRecorder | None,
        roles: Mapping[str, str],
        kind: SpendKind = "run",
    ) -> None:
        super().__init__(metering, recorder, kind)
        self._inner = inner
        self._roles = roles

    async def rerank(
        self, query: str, docs: Sequence[str], top_n: int, *, role: str = "reranker"
    ) -> RerankResult:
        self._allow(role)
        return await self._guarded(lambda: self._rerank(query, docs, top_n, role))

    async def _rerank(self, query: str, docs: Sequence[str], top_n: int, role: str) -> RerankResult:
        alias = self._roles[role]
        self._exclude(await self._m.limiter.acquire(alias))
        offset = self._offset(self._m.clock.monotonic_ms())

        async def call() -> RerankResult:
            return await self._inner.rerank(query, docs, top_n, alias=alias)

        attempted = await with_retries(call, self._m.retry, self._m.clock, self._m.rng)
        self._exclude(attempted.excluded_ms)
        result = attempted.value
        self._record_simple(
            "rerank",
            role,
            alias,
            result.upstream_model,
            result.usage,
            result.latency_ms,
            offset,
            attempted.attempts,
        )
        return result


class ToolMeter:
    """Counts tool executions for `tool_calls_per_task` and times each as a stage (`tool`
    unless the tool says otherwise)."""

    def __init__(self, recorder: SampleRecorder, clock: Clock) -> None:
        self._recorder = recorder
        self._clock = clock

    def record(self, name: str, n: int = 1) -> None:
        self._recorder.tool_calls += n

    def start(self, name: str) -> tuple[float, float]:
        """Counts one execution of `name`; pass the result to `finish` when it returns."""
        self.record(name)
        return self._recorder.mark(self._clock.monotonic_ms())

    def finish(self, mark: tuple[float, float], stage: str = TOOL_STAGE) -> None:
        self._recorder.add_stage(stage, self._recorder.elapsed(mark, self._clock.monotonic_ms()))

    @asynccontextmanager
    async def timed(self, name: str, *, stage: str = TOOL_STAGE) -> AsyncIterator[None]:
        """For tools the lesson calls itself: `async with ctx.tools.timed("search"): ...`."""
        mark = self.start(name)
        try:
            yield
        finally:
            self.finish(mark, stage)

    def langchain_callback(self) -> Any:
        from lab.adapters.langchain_model import ToolMeteringCallback

        return ToolMeteringCallback(self)


def merge_extras(
    alias: str, models: ModelsConfig, extra: Mapping[str, JSON] | None
) -> dict[str, JSON]:
    """The alias's lab-side extras (models.toml) plus the request's; a key set by both is a
    configuration error rather than a silent override."""
    cfg = models.aliases.get(alias)
    base = dict(cfg.extra) if cfg else {}
    clash = sorted(set(base) & set(extra or {}))
    if clash:
        raise ConfigError(
            f"request sets {', '.join(clash)}, which models.toml already sets for alias {alias}"
        )
    return base | dict(extra or {})


@dataclass(frozen=True)
class RequestDefaults:
    temperature: float
    seed: int
    max_tokens: int | None


class RunContext:
    """What a variant sees for one sample. All I/O goes through it."""

    def __init__(
        self,
        *,
        llm: MeteredGateway,
        embedder: MeteredEmbedder | None,
        reranker: MeteredReranker | None,
        tools: ToolMeter,
        span: SpanHandle,
        roles: Mapping[str, str],
        models: ModelsConfig,
        defaults: RequestDefaults,
        today: dt.date,
        recorder: SampleRecorder,
        clock: Clock,
        expectations: GatewayExpectations = NO_EXPECTATIONS,
        config_hash: str = "",
        prompts: PromptRegistry | None = None,
    ) -> None:
        self.llm = llm
        self._embedder = embedder
        self.reranker = reranker
        self.tools = tools
        self.span = span
        self.today = today
        self.seed = defaults.seed
        self._roles = roles
        self._models = models
        self._defaults = defaults
        self._recorder = recorder
        self._clock = clock
        self._expectations = expectations
        self._config_hash = config_hash
        self.prompts = prompts

    @property
    def config_hash(self) -> str:
        """The variant run's config hash: unique per (lesson, variant, config)."""
        return self._config_hash

    @asynccontextmanager
    async def stage(
        self, name: str, metadata: Mapping[str, JSON] | None = None
    ) -> AsyncIterator[SpanHandle]:
        """Times a pipeline stage into the record's `stages[name]` (rate-limit waits excluded)
        and opens a child span; gateway calls inside carry its `traceparent`."""
        parent = _STAGE_SPAN.get() or self.span
        scope = CALL_SCOPE.get()
        mark = self._recorder.mark(self._clock.monotonic_ms())
        with parent.span(name, metadata) as child:
            span_token = _STAGE_SPAN.set(child)
            scope_token = (
                CALL_SCOPE.set(replace(scope, traceparent=child.traceparent() or scope.traceparent))
                if scope is not None
                else None
            )
            try:
                yield child
            finally:
                if scope_token is not None:
                    CALL_SCOPE.reset(scope_token)
                _STAGE_SPAN.reset(span_token)
                self._recorder.add_stage(
                    name, self._recorder.elapsed(mark, self._clock.monotonic_ms())
                )

    @asynccontextmanager
    async def unmeasured(self) -> AsyncIterator[None]:
        """Evaluation inside a variant (a Ragas judge): the time inside is excluded from
        `wall_ms`. Only overhead roles may call inside, and nothing measured may follow."""
        mark = self._recorder.mark(self._clock.monotonic_ms())
        self._recorder.unmeasured = "inside"
        try:
            yield
        finally:
            self._recorder.excluded_ms += self._recorder.elapsed(mark, self._clock.monotonic_ms())
            self._recorder.unmeasured = "after"

    @property
    def embedder(self) -> MeteredEmbedder:
        if self._embedder is None:
            raise RuntimeError("this lesson has no 'embedder' role configured")
        return self._embedder

    def model(self, role: str) -> str:
        """The gateway alias for a role. Lessons never hard-code aliases."""
        try:
            return self._roles[role]
        except KeyError:
            raise KeyError(f"role '{role}' is not in the lesson's roles") from None

    def supports(self, role: str, capability: str) -> bool:
        cfg = self._models.aliases.get(self.model(role))
        return bool(cfg and getattr(cfg, capability, False))

    def request(
        self,
        role: str,
        messages: Sequence[Message],
        *,
        tools: Sequence[ToolSpec] = (),
        tool_choice: str | None = None,
        response_format: JSON = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        extra: Mapping[str, JSON] | None = None,
        proxy: Mapping[str, JSON] | None = None,
        expect: bool = False,
        prompt: PromptRef | None = None,
    ) -> ChatRequest:
        """`proxy`: LiteLLM features as top-level body keys (`cache`, `disable_fallbacks`,
        `guardrails`, `metadata`, `tags`). `expect=True`: the call is covered by the variant's
        gateway expectations (lesson 8) and may go only to a `[gateway_demo]` alias.
        `prompt`: link the generation to a PromptRegistry version (EXT-17)."""
        alias = self.model(role)
        body = dict(proxy or {})
        if prompt is not None:
            raw_meta = body.get("metadata")
            meta = dict(raw_meta) if isinstance(raw_meta, dict) else {}
            # LiteLLM langfuse_otel maps these onto the observation's prompt name/version.
            meta.setdefault("existing_prompt_name", prompt.name)
            meta.setdefault("existing_prompt_version", prompt.version)
            body["metadata"] = meta
        return ChatRequest(
            role=role,
            alias=alias,
            messages=tuple(messages),
            tools=tuple(tools),
            tool_choice=tool_choice,
            response_format=response_format,
            temperature=self._defaults.temperature if temperature is None else temperature,
            seed=self._defaults.seed if self.supports(role, "supports_seed") else None,
            max_tokens=max_tokens or self._defaults.max_tokens,
            extra=merge_extras(alias, self._models, extra),
            proxy=self._proxy(alias, body or None, expect),
            expect=expect,
        )

    def _proxy(self, alias: str, proxy: Mapping[str, JSON] | None, expect: bool) -> dict[str, JSON]:
        body = dict(proxy or {})
        if expect:
            demo = self._models.gateway_demo.aliases
            if self._expectations.is_default:
                raise ConfigError("expect=True needs GatewayExpectations on the variant")
            if alias not in demo:
                raise ConfigError(
                    f"a covered call (expect=True) went to {alias}; covered calls may only use"
                    f" the [gateway_demo] aliases in models.toml ({', '.join(demo) or 'none'})"
                )
        if requested_namespace(body) is not None:
            raise ConfigError("proxy.cache.namespace is set by the lab, not by the variant")
        cache = body.get("cache")
        if expect and self._expectations.cache and isinstance(cache, dict):
            body["cache"] = {**cache, "namespace": cache_namespace(self._config_hash)}
        return body

    async def chat(self, role: str, messages: Sequence[Message], **kwargs: Any) -> ChatResult:
        return await self.llm.complete(self.request(role, messages, **kwargs))

    async def try_chat(
        self, role: str, messages: Sequence[Message], **kwargs: Any
    ) -> ChatResult | GatewayError:
        """Lesson 8: one attempt, covered by the variant's expectations; a connection error,
        timeout, 5xx or guardrail block comes back as a `GatewayError` (recorded, cost 0, the
        sample stays `ok`) instead of being retried or raised."""
        if not self._expectations.errors_as_data:
            raise ConfigError(
                "ctx.try_chat needs GatewayExpectations(errors_as_data=True) on the variant"
            )
        return await self.llm.try_complete(self.request(role, messages, expect=True, **kwargs))

    def chat_model(self, role: str = "generator", **model_kwargs: Any) -> BaseChatModel:
        """A LangChain chat model whose calls go through this context's metered gateway."""
        from lab.adapters.langchain_model import GatewayChatModel

        return GatewayChatModel(context=self, role=role, **model_kwargs)


@dataclass
class ArtifactCache:
    """Directory for `prepare` outputs, keyed by (lesson, prepare_version, dataset revision)."""

    directory: Any  # pathlib.Path

    def path(self, name: str) -> Any:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self.directory / name


def _bm25_factory(
    *, k1: float = 1.5, b: float = 0.75, tokenizer: Callable[[str], list[str]] | None = None
) -> KeywordIndex:
    from lab.adapters.bm25_index import Bm25Index

    return Bm25Index(k1=k1, b=b, tokenizer=tokenizer)


@dataclass
class PrepareContext:
    """For one-off setup: indexing a corpus, embedding a tool catalog. Calls are metered under
    the `prepare` spend kind: counted in the budget, not in step metrics.

    `prepare` receives only the selected samples, but `artifacts` is keyed by lesson,
    `prepare_version` and dataset revision, not by selection: anything cached there must be
    derived from the full pinned files (`files`), never from the selected samples."""

    llm: MeteredGateway
    embedder: MeteredEmbedder | None
    vector_store: VectorStoreFactory  # (name, dim, *, exact=False); in-memory stores are exact
    artifacts: ArtifactCache
    roles: Mapping[str, str]
    clock: Clock
    files: DatasetFetcher  # verified, cached files of the lesson's locked datasets
    reranker: MeteredReranker | None = None  # role `reranker`, spend kind `prepare`
    postgres_url: str | None = None  # the lab Postgres in live mode; None in fake and replay
    prompts: PromptRegistry | None = None
    converter: CachedConverter | None = None
    _keyword_index: Callable[..., KeywordIndex] = field(repr=False, default=_bm25_factory)

    def keyword_index(
        self,
        *,
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Callable[[str], list[str]] | None = None,
    ) -> KeywordIndex:
        return self._keyword_index(k1=k1, b=b, tokenizer=tokenizer)
