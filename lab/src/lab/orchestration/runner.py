"""`lab run`: measure every variant of a lesson over a seeded sample (spec §5, §6.1).

Resolve config -> load dataset -> select sample -> config hash per variant -> skip cached
samples -> budget pre-check -> warmup -> prepare -> interleaved bounded-concurrency execution ->
pure scoring -> append records -> live projection / health / hard stop -> manifests. Resumable.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import random
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from lab.domain.budget import Abort, Proceed, budget_decision, project_spend
from lab.domain.opencode_go import prepare_session, sample_session, warmup_session
from lab.domain.provenance import NO_COMMIT
from lab.domain.runs import mode_transition
from lab.domain.sampling import Selectable, select_per_stratum, select_sample
from lab.domain.scheduling import interleave, sequential
from lab.domain.surcharge import active_window, first_overlap
from lab.domain.types import (
    WARMUP_ROLE,
    BudgetEstimate,
    ChatRequest,
    Message,
    RunManifest,
    SampleRecord,
)
from lab.domain.types import RunStatus as ManifestStatus
from lab.domain.verification import transport_error_rate
from lab.lesson_api import LessonModule, dataset_infos, sample_dataset
from lab.orchestration.context import (
    ArtifactCache,
    BudgetExceededError,
    BudgetTracker,
    MeteredEmbedder,
    MeteredGateway,
    MeteredReranker,
    Metering,
    PrepareContext,
    RateLimiter,
    RequestDefaults,
    RunContext,
    SampleRecorder,
    ToolMeter,
    merge_extras,
)
from lab.orchestration.deps import ConfigError, Deps, VariantPlan, plan_variants
from lab.orchestration.estimate import (
    cache_share_warnings,
    chat_aliases,
    estimate_plans,
    projected_duration_s,
)
from lab.orchestration.retry import RetryPolicy, TransportExhaustedError
from lab.ports import (
    CALL_SCOPE,
    GATEWAY_SESSION,
    CallScope,
    FatalGatewayError,
    ProviderQuotaExhausted,
    TransportError,
)

type RunStatus = Literal["complete", "aborted", "refused", "unhealthy", "dry_run", "up_to_date"]
EXIT_CODES: dict[str, int] = {
    "complete": 0,
    "up_to_date": 0,
    "dry_run": 0,
    "refused": 2,
    "aborted": 2,
    "unhealthy": 3,
}


@dataclass(frozen=True)
class RunOptions:
    sample: int | None = None
    variants: list[str] | None = None
    concurrency: int | None = None
    max_usd: float | None = None
    force: bool = False
    sequential: bool = False
    dry_run: bool = False
    allow_peak: bool = False  # live: start even inside a provider surcharge window


@dataclass
class VariantSummary:
    variant_id: str
    config_hash: str
    selected: int
    cached_before: int
    measured: int = 0
    transport_errors: int = 0
    crashes: int = 0
    status: str = "planned"


@dataclass
class RunSummary:
    lesson_id: str
    status: RunStatus
    reason: str | None = None
    estimate: BudgetEstimate | None = None
    variants: list[VariantSummary] = field(default_factory=list)
    spent_usd: float = 0.0
    ledger_total_usd: float = 0.0
    total_cap_usd: float = 0.0
    run_cap_usd: float = 0.0
    warnings: list[str] = field(default_factory=list)

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.status]


class RunRefusedError(RuntimeError):
    pass


def select_lesson_sample[S: Selectable](
    lesson: LessonModule[Any, Any, Any], samples: Sequence[S], n: int | None
) -> list[S]:
    """The seeded selection for `--sample n` (None: `default_sample`); per stratum when
    `default_sample` is a mapping."""
    if isinstance(lesson.default_sample, Mapping):
        try:
            return select_per_stratum(samples, lesson.default_sample, lesson.sample_seed, n)
        except ValueError as exc:
            raise ConfigError(f"lesson {lesson.id}: {exc}") from exc
    size = n if n is not None else lesson.default_sample
    return select_sample(samples, size, lesson.sample_seed, lesson.stratify)


@dataclass
class _Work:
    plan: VariantPlan
    samples: dict[str, Any]  # sample id -> sample, for this variant's remaining samples
    summary: VariantSummary
    positions: dict[str, int]  # sample id -> index in the selected prefix
    selected_ids: list[str]  # this variant's share of the selection (its strata)


async def run_lesson(
    lesson: LessonModule[Any, Any, Any], opts: RunOptions, deps: Deps
) -> RunSummary:
    plans = plan_variants(lesson, deps, variant_ids=opts.variants, concurrency=opts.concurrency)
    if not plans:
        raise ConfigError(f"lesson {lesson.id} has no variants to run")
    roles = plans[0].config.roles
    upstreams = {a: u for p in plans for a, u in p.config.upstreams.items()}
    if deps.resolve_upstreams is not None:
        resolved = await deps.resolve_upstreams(set(upstreams))
        wrong = {a: resolved.get(a) for a, u in upstreams.items() if resolved.get(a) != u}
        if wrong:
            detail = ", ".join(
                f"{a} -> {u} (models.toml: {upstreams[a]})" for a, u in wrong.items()
            )
            raise ConfigError(f"gateway serves different models than models.toml: {detail}")
    unpriced = sorted(set(upstreams.values()) - set(deps.pricing.models))
    if unpriced:
        raise ConfigError(f"no price in pricing.toml for: {', '.join(unpriced)}")

    samples = await lesson.dataset.load(deps.fetcher)
    selected = select_lesson_sample(lesson, samples, opts.sample)
    names = {i.name for i in dataset_infos(lesson.dataset)}
    strays = sorted({d for s in selected if (d := sample_dataset(s)) and d not in names})
    if strays:
        raise ConfigError(f"lesson {lesson.id}: samples name unknown dataset(s): {strays}")

    works: list[_Work] = []
    for plan in plans:
        mine = [s for s in selected if plan.strata is None or s.stratum in plan.strata]
        selected_ids = [s.id for s in mine]
        existing = deps.store.load(plan.key)
        transition = mode_transition(
            existing[0].mode if existing else None, deps.mode, force=opts.force
        )
        if transition == "refuse":
            raise RunRefusedError(
                f"{plan.variant.id} has live measurements for this configuration; a {deps.mode}"
                " run would replace them (pass --force to discard them)"
            )
        cached = {r.sample_id for r in existing[1]} if existing and transition == "reuse" else set()
        works.append(
            _Work(
                plan=plan,
                samples={s.id: s for s in mine if s.id not in cached},
                summary=VariantSummary(
                    variant_id=plan.variant.id,
                    config_hash=plan.key.config_hash,
                    selected=len(mine),
                    cached_before=len(cached & set(selected_ids)),
                ),
                positions={sid: i for i, sid in enumerate(selected_ids)},
                selected_ids=selected_ids,
            )
        )
        works[-1].summary.status = transition

    limits = deps.lab.limits(opts.max_usd)
    ledger_total = sum(e.usd for e in deps.ledger.entries())
    remaining = {w.plan.variant.id: list(w.samples.values()) for w in works}
    prepare_calls = lesson.prepare_estimate() if lesson.prepare_estimate else ()
    estimate = estimate_plans(plans, remaining, deps, prepare=prepare_calls)
    summary = RunSummary(
        lesson_id=lesson.id,
        status="dry_run",
        estimate=estimate,
        variants=[w.summary for w in works],
        ledger_total_usd=ledger_total,
        total_cap_usd=limits.total_max_usd,
        run_cap_usd=limits.max_usd,
        warnings=cache_share_warnings(lesson.id, plans, remaining, deps),
    )
    decision = budget_decision(
        estimate.total_usd, 0.0, ledger_total, limits, tokens=estimate.total_tokens
    )
    models = set(upstreams.values())
    now = deps.clock.now()
    window = active_window(now, deps.pricing.surcharge_windows, models)
    duration = projected_duration_s(plans, remaining, opts.concurrency, deps)
    ahead = first_overlap(
        now, now + dt.timedelta(seconds=duration), deps.pricing.surcharge_windows, models
    )
    if window is not None:
        summary.warnings.append(
            f"now is inside the surcharge window {window.label()}: a live run refuses to start"
            " (--allow-peak overrides, and the run is marked)"
        )
    elif ahead is not None:
        summary.warnings.append(
            f"a run started now lasts about {duration / 60:.0f} min and crosses the surcharge"
            f" window {ahead.label()}"
        )
    if opts.dry_run:
        if isinstance(decision, Abort):
            summary.reason = decision.reason
        return summary
    if isinstance(decision, Abort):
        summary.status, summary.reason = "refused", f"estimate refused: {decision.reason}"
        return summary
    assert isinstance(decision, Proceed)
    surcharge: str | None = None
    if deps.mode == "live" and window is not None:
        if not opts.allow_peak:
            summary.status = "refused"
            summary.reason = (
                f"inside the surcharge window {window.label()} for"
                f" {', '.join(sorted(set(window.models) & models) or models)}: cost chips would"
                " depend on the hour; run outside it or pass --allow-peak"
            )
            return summary
        surcharge = window.label()
    if deps.mode == "live" and deps.quota is not None:
        usage = await deps.quota()
        spent = usage.exhausted() if usage is not None else None
        if spent is not None:
            summary.status = "refused"
            summary.reason = f"OpenCode Go allowance is exhausted: {spent.describe()}"
            return summary
        if usage is not None and usage.near_limit():
            summary.warnings.append(
                "OpenCode Go allowance near its limit: "
                + "; ".join(w.describe() for w in usage.near_limit())
            )

    pending = [w for w in works if w.samples]
    commit = deps.git.head_commit() or NO_COMMIT
    dirty = deps.git.is_dirty()
    started = deps.clock.now()
    if not pending:
        for w in works:
            _reselect(deps, w)
            w.summary.status = "cached"
        summary.status = "up_to_date"
        return summary

    with deps.run_lock():
        budget = BudgetTracker(
            limits=limits,
            ledger=deps.ledger,
            pricing=deps.pricing,
            lesson_id=lesson.id,
            mode=deps.mode,
            clock=deps.clock,
        )
        metering = Metering(
            budget=budget,
            limiter=RateLimiter(deps.models, deps.clock),
            retry=RetryPolicy(max_attempts=deps.lab.max_attempts),
            clock=deps.clock,
            rng=random.Random(f"retry:{lesson.sample_seed}"),
            models=deps.models,
            generations_from_lab=deps.lab.tracing.generations == "lab",
        )
        stamp = _Stamp(commit, dirty, started, surcharge)
        for w in works:
            if w.summary.status == "reset":
                deps.store.reset(w.plan.key)
            _write_manifest(deps, w, stamp, "running", None)

        try:
            await _warmup(lesson.id, roles, metering, deps)
            pctx = prepare_context(lesson, roles, metering, deps)
            prepared = await _prepare(lesson, selected, pctx)
            async with _lifespan(lesson, pctx, prepared) as resources:
                outcome = await _execute(
                    lesson,
                    works,
                    [s.id for s in selected],
                    roles,
                    metering,
                    deps,
                    opts,
                    resources,
                )
        except ProviderQuotaExhausted as exc:
            outcome = _Outcome("aborted", str(exc))
        deps.tracer.flush()
        await _enrich(lesson, works, deps)

        for w in works:
            done = deps.store.cached_sample_ids(w.plan.key)
            complete = all(s in done for s in w.selected_ids)
            status: ManifestStatus = "complete" if complete else "aborted"
            w.summary.status = status
            reason = None if complete else (outcome.reason or "interrupted")
            _write_manifest(deps, w, stamp, status, reason)
        summary.spent_usd = budget.run_spent
        summary.ledger_total_usd = budget.ledger_total_at_start + (
            budget.run_spent if deps.mode == "live" else 0.0
        )
        summary.status = outcome.status
        summary.reason = outcome.reason
        if summary.status == "complete" and any(w.summary.status != "complete" for w in works):
            summary.status = "aborted"
    if outcome.config_error:
        raise ConfigError(outcome.config_error)
    return summary


@dataclass(frozen=True)
class _Stamp:
    commit: str
    dirty: bool
    started: dt.datetime
    surcharge: str | None


def _write_manifest(
    deps: Deps,
    w: _Work,
    stamp: _Stamp,
    status: ManifestStatus,
    reason: str | None,
) -> None:
    deps.store.write_manifest(
        w.plan.key,
        RunManifest(
            config=w.plan.config,
            config_hash=w.plan.key.config_hash,
            mode=deps.mode,
            lab_commit=stamp.commit,
            dirty=stamp.dirty,
            started_at=stamp.started,
            finished_at=None if status == "running" else deps.clock.now(),
            status=status,
            abort_reason=reason,
            pricing_version=deps.pricing.version,
            variant_source_digest=w.plan.digest,
            sample_ids=w.selected_ids,
            surcharge_window=stamp.surcharge,
        ),
    )


def _reselect(deps: Deps, w: _Work) -> None:
    """Every selected sample is cached (e.g. the sample shrank): point the manifest at the new
    selection, keeping the provenance of the run that measured it."""
    existing = deps.store.load(w.plan.key)
    selected_ids = w.selected_ids
    if existing is None or existing[0].sample_ids == selected_ids:
        return
    deps.store.write_manifest(
        w.plan.key,
        existing[0].model_copy(
            update={"sample_ids": selected_ids, "status": "complete", "abort_reason": None}
        ),
    )


async def _warmup(lesson_id: str, roles: dict[str, str], metering: Metering, deps: Deps) -> None:
    """Unmeasured minimal calls per chat alias, so cold starts do not skew latency. Gateway demo
    aliases are broken or slow on purpose and are not warmed."""
    gateway = MeteredGateway(deps.gateway, metering, None, kind="warmup")
    token = GATEWAY_SESSION.set(warmup_session(lesson_id))
    demo = set(deps.models.gateway_demo.aliases)
    try:
        for alias in (a for a in chat_aliases(roles) if a not in demo):
            for _ in range(deps.lab.warmup_calls):
                req = ChatRequest(
                    role=WARMUP_ROLE,
                    alias=alias,
                    messages=(Message(role="user", content="Reply with OK."),),
                    max_tokens=1,
                    extra=merge_extras(alias, deps.models, None),
                )
                try:
                    await gateway.complete(req)
                except (TransportExhaustedError, TransportError):
                    break
    finally:
        GATEWAY_SESSION.reset(token)


async def _prepare(
    lesson: LessonModule[Any, Any, Any], selected: Sequence[Any], pctx: PrepareContext
) -> Any:
    if lesson.prepare is None:
        return None
    token = GATEWAY_SESSION.set(prepare_session(lesson.id, lesson.prepare_version))
    try:
        return await lesson.prepare(pctx, selected)
    finally:
        GATEWAY_SESSION.reset(token)


@asynccontextmanager
async def _lifespan(
    lesson: LessonModule[Any, Any, Any], pctx: PrepareContext, prepared: Any
) -> AsyncIterator[Any]:
    if lesson.lifespan is None:
        yield prepared
        return
    token = GATEWAY_SESSION.set(prepare_session(lesson.id, lesson.prepare_version))
    try:
        async with lesson.lifespan(pctx, prepared) as resources:
            yield resources
    finally:
        GATEWAY_SESSION.reset(token)


def prepare_context(
    lesson: LessonModule[Any, Any, Any], roles: dict[str, str], metering: Metering, deps: Deps
) -> PrepareContext:
    from lab.adapters.converters import CachedConverter, DoclingServeConverter, PypdfTextExtractor
    from lab.adapters.settings import Env

    embedder = (
        MeteredEmbedder(deps.embeddings, metering, None, roles, kind="prepare")
        if deps.embeddings is not None and "embedder" in roles
        else None
    )
    reranker = (
        MeteredReranker(deps.reranker, metering, None, roles, kind="prepare")
        if deps.reranker is not None and "reranker" in roles
        else None
    )
    converter: CachedConverter | None = None
    if lesson.documents is not None:
        env = Env()
        converters: dict[str, Any] = {"pypdf": PypdfTextExtractor()}
        converters["docling"] = DoclingServeConverter(env.docling_url) if env.docling_url else None
        converter = CachedConverter(
            deps.store.conversions_dir()
            if hasattr(deps.store, "conversions_dir")
            else deps.store.artifacts_dir(lesson.id, "conversions"),
            converters,
            lesson_id=lesson.id,
        )
    return PrepareContext(
        llm=MeteredGateway(deps.gateway, metering, None, kind="prepare"),
        embedder=embedder,
        vector_store=deps.vector_store,
        artifacts=ArtifactCache(
            deps.store.artifacts_dir(
                lesson.id, f"{lesson.prepare_version}-{lesson.dataset.info.revision}"
            )
        ),
        roles=roles,
        clock=deps.clock,
        files=deps.fetcher,
        reranker=reranker,
        postgres_url=deps.postgres_url if deps.mode == "live" else None,
        prompts=deps.prompts,
        converter=converter,
        _keyword_index=deps.keyword_index,
    )


@dataclass
class _Outcome:
    status: RunStatus = "complete"
    reason: str | None = None
    config_error: str | None = None


async def _execute(
    lesson: LessonModule[Any, Any, Any],
    works: list[_Work],
    selected_ids: list[str],
    roles: dict[str, str],
    metering: Metering,
    deps: Deps,
    opts: RunOptions,
    resources: Any,
) -> _Outcome:
    by_variant = {w.plan.variant.id: w for w in works if w.samples}
    variant_ids = list(by_variant)
    order = (
        sequential(variant_ids, selected_ids)
        if opts.sequential
        else interleave(variant_ids, selected_ids, lesson.sample_seed)
    )
    items = [(v, s) for v, s in order if s in by_variant[v].samples]
    total_items = len(items)
    concurrency = opts.concurrency or deps.lab.concurrency
    semaphore = asyncio.Semaphore(concurrency)
    outcome = _Outcome()
    finished: list[SampleRecord] = []
    budget = metering.budget
    limits = budget.limits

    def stop(status: RunStatus, reason: str) -> None:
        if outcome.status == "complete":
            outcome.status, outcome.reason = status, reason
        budget.stop(Abort("run", reason))

    async def one(variant_id: str, sample_id: str) -> None:
        async with semaphore:
            if outcome.status != "complete":
                return
            w = by_variant[variant_id]
            record = await _run_item(
                lesson, w, w.samples[sample_id], roles, metering, deps, resources
            )
            if record is None:
                if budget.stopped is not None:
                    stop("aborted", f"budget hard stop: {budget.stopped.reason}")
                return
            deps.store.append(w.plan.key, [record])
            w.summary.measured += 1
            w.summary.transport_errors += record.status == "transport_error"
            w.summary.crashes += record.status == "crash"
            finished.append(record)
            done = len(finished)
            if done >= deps.lab.probe_samples * len(variant_ids) and done < total_items:
                projected = project_spend(budget.run_spent, done, total_items - done)
                decision = budget_decision(
                    projected - budget.run_spent,
                    budget.run_spent,
                    budget.ledger_total_at_start,
                    limits,
                )
                if isinstance(decision, Abort):
                    stop(
                        "aborted",
                        f"projected spend US$ {projected:.2f} after {done} samples: "
                        f"{decision.reason}",
                    )
            rate = transport_error_rate(finished)
            if (
                done >= deps.lab.min_samples_for_abort
                and rate is not None
                and rate > deps.lab.transport_error_abort
            ):
                stop(
                    "unhealthy",
                    f"transport error rate {rate:.1%} above {deps.lab.transport_error_abort:.0%}",
                )

    async def guarded(variant_id: str, sample_id: str) -> None:
        deps.clock.fork()
        try:
            await one(variant_id, sample_id)
        except FatalGatewayError as exc:
            stop("aborted", f"{variant_id}/{sample_id}: {exc}")
        except ConfigError as exc:
            outcome.config_error = outcome.config_error or f"{variant_id}/{sample_id}: {exc}"
            stop("aborted", outcome.config_error)

    await asyncio.gather(*(asyncio.create_task(guarded(v, s)) for v, s in items))
    return outcome


async def _run_item(
    lesson: LessonModule[Any, Any, Any],
    w: _Work,
    sample: Any,
    roles: dict[str, str],
    metering: Metering,
    deps: Deps,
    resources: Any,
) -> SampleRecord | None:
    from lab.domain.tracing import should_trace
    from lab.lesson_api import tracing_of

    plan = w.plan
    trace_seed = f"{plan.key.config_hash}:{sample.id}"
    policy = tracing_of(plan.variant)
    decided_id, traced = should_trace(policy, trace_seed)
    with deps.tracer.sample_span(
        lesson=lesson.id,
        variant=plan.variant.id,
        run_id=plan.key.config_hash,
        sample_id=sample.id,
        mode=deps.mode,
        trace_seed=trace_seed,
        metadata={"stratum": sample.stratum},
        trace_id=decided_id,
        traced=traced,
    ) as span:
        GATEWAY_SESSION.set(sample_session(lesson.id, plan.key.config_hash, sample.id))
        CALL_SCOPE.set(
            CallScope(
                lesson=lesson.id,
                variant=plan.variant.id,
                sample_id=sample.id,
                sample_index=w.positions[sample.id],
                traceparent=span.traceparent(),
            )
        )
        recorder = SampleRecorder(started_ms=deps.clock.monotonic_ms())
        m = replace(metering, span=span)
        ctx = RunContext(
            llm=MeteredGateway(deps.gateway, m, recorder),
            embedder=MeteredEmbedder(deps.embeddings, m, recorder, roles)
            if deps.embeddings is not None and "embedder" in roles
            else None,
            reranker=MeteredReranker(deps.reranker, m, recorder, roles)
            if deps.reranker is not None and "reranker" in roles
            else None,
            tools=ToolMeter(recorder, deps.clock),
            span=span,
            roles=roles,
            models=deps.models,
            defaults=RequestDefaults(
                temperature=plan.config.temperature,
                seed=plan.config.seed or 0,
                max_tokens=plan.config.max_tokens,
            ),
            today=plan.config.today or deps.clock.now().date(),
            recorder=recorder,
            clock=deps.clock,
            expectations=plan.expectations,
            config_hash=plan.key.config_hash,
            prompts=deps.prompts,
        )
        status: Any = "ok"
        output: Any = None
        error: str | None = None
        try:
            result = await plan.variant.run(sample, ctx, resources)
            output = result.model_dump(mode="json")
        except BudgetExceededError:
            recorder.refused = True
        except (FatalGatewayError, ConfigError):
            _ledger(metering.budget, recorder, plan)
            raise
        except TransportExhaustedError as exc:
            status, error = "transport_error", str(exc)
        except Exception as exc:
            status, error = "crash", f"{type(exc).__name__}: {exc}"
        if recorder.refused:
            _ledger(metering.budget, recorder, plan)
            return None
        if status == "ok" and recorder.transport_failed:
            status, error = "transport_error", recorder.transport_failed
        wall = deps.clock.monotonic_ms() - recorder.started_ms - recorder.excluded_ms
        scores: dict[str, Any] = {}
        if status == "ok":
            try:
                scores = dict(lesson.score(sample, result))
            except Exception as exc:
                status, error = "crash", f"score: {type(exc).__name__}: {exc}"
        span.update(output=output, metadata={"status": status, **scores})
        for name, value in scores.items():
            if isinstance(value, bool | int | float):
                span.score(name, value)
        record = SampleRecord(
            sample_id=sample.id,
            stratum=sample.stratum,
            dataset=sample_dataset(sample),
            status=status,
            output=output,
            scores=scores,
            calls=recorder.calls,
            tool_calls=recorder.tool_calls,
            wall_ms=round(max(wall, 0.0), 3),
            excluded_ms=round(recorder.excluded_ms, 3),
            error=error,
            trace_id=span.trace_id if traced else decided_id,
            traced=traced,
            stages=recorder.stages,
        )
    _ledger(metering.budget, recorder, plan)
    return record


def _ledger(budget: BudgetTracker, recorder: SampleRecorder, plan: VariantPlan) -> None:
    budget.ledger_batch(
        recorder.calls,
        kind="run",
        variant=plan.variant.id,
        config_hash=plan.key.config_hash,
        costs=recorder.costs,
    )


async def _enrich(lesson: LessonModule[Any, Any, Any], works: list[_Work], deps: Deps) -> None:
    """Run the lesson's enrichment hook for listed variants (EXT-16)."""
    enrichment = lesson.enrichment
    if enrichment is None or deps.traces is None:
        return
    from lab.domain.config import ConfigError

    for w in works:
        if w.plan.variant.id not in enrichment.variants:
            continue
        stored = deps.store.load(w.plan.key)
        if stored is None:
            continue
        _, records = stored
        scored = await enrichment.run(deps.traces, records)
        collisions = {
            key
            for record in records
            for key in scored.get(record.sample_id, {})
            if key in record.scores
        }
        if collisions:
            raise ConfigError(
                f"enrichment keys collide with score keys on {w.plan.variant.id}:"
                f" {', '.join(sorted(collisions))}"
            )
        deps.store.write_enrichment(w.plan.key, enrichment.version, scored)


async def enrich_lesson(
    lesson: LessonModule[Any, Any, Any],
    deps: Deps,
    *,
    variants: Sequence[str] | None = None,
) -> None:
    """`lab enrich`: re-run enrichment for cached records (ingestion can lag)."""
    from lab.domain.config import ConfigError

    enrichment = lesson.enrichment
    if enrichment is None:
        raise ConfigError(f"lesson '{lesson.id}' has no enrichment hook")
    if deps.traces is None:
        raise ConfigError("no TraceReader configured (need Langfuse credentials or a fake)")
    plans = plan_variants(lesson, deps, variant_ids=list(variants) if variants else None)
    for plan in plans:
        if plan.variant.id not in enrichment.variants:
            continue
        stored = deps.store.load(plan.key)
        if stored is None:
            continue
        _, records = stored
        scored = await enrichment.run(deps.traces, records)
        deps.store.write_enrichment(plan.key, enrichment.version, scored)
