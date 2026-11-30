"""`lab export`: build `lessons/<id>.json` from the run cache only (spec §6.4). No network."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Any

from lesson_contract import ContractViolation, DatasetRef, Lesson
from pydantic import ValidationError

from lab.domain import issues as codes
from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.domain.diagnostics import variant_diagnostics
from lab.domain.issues import LabIssue, blocking
from lab.domain.provenance import build_provenance, models_used
from lab.domain.traces import representative_sample, trace_url
from lab.domain.types import LessonResults, RunManifest, SampleRecord, VariantResult
from lab.domain.verification import (
    ClaimCheck,
    HealthThresholds,
    check_claims,
    commit_issues,
    enrichment_issues,
    gateway_issues,
    pricing_issues,
    run_health_issues,
    run_presence_issues,
    staleness_issues,
    verify_measured_numbers,
)
from lab.lesson_api import LessonModule, dataset_infos
from lab.orchestration.deps import Deps, VariantPlan, plan_variants
from lab.ports import ContractIO


@dataclass(frozen=True)
class ExportOptions:
    check_only: bool = False
    allow_stale: bool = False
    allow_mixed_commits: bool = False
    concurrency: int | None = None


@dataclass
class ExportReport:
    lesson_id: str
    issues: list[LabIssue] = field(default_factory=list)
    written: str | None = None
    results: LessonResults | None = None
    lesson: Lesson | None = None

    @property
    def ok(self) -> bool:
        return not blocking(self.issues)


def load_results(
    lesson: LessonModule[Any, Any, Any], deps: Deps, opts: ExportOptions
) -> tuple[LessonResults | None, list[LabIssue]]:
    """Runs for the current configuration -> checks -> aggregated `LessonResults`."""
    plans = plan_variants(lesson, deps, concurrency=opts.concurrency)
    found: list[LabIssue] = []
    loaded: dict[str, tuple[VariantPlan, RunManifest, list[SampleRecord]]] = {}
    thresholds = HealthThresholds(
        transport_error_rate=deps.lab.transport_error_abort,
        min_samples_for_rate=deps.lab.min_samples_for_abort,
    )
    enrichment = lesson.enrichment
    for plan in plans:
        stored = deps.store.load(plan.key)
        manifest, records = stored if stored else (None, [])
        presence = run_presence_issues(plan.variant.id, manifest, records)
        found += presence
        if presence or manifest is None:
            continue
        order = {sid: i for i, sid in enumerate(manifest.sample_ids)}
        selected = sorted(
            (r for r in records if r.sample_id in order), key=lambda r: order[r.sample_id]
        )
        needs_enrichment = enrichment is not None and plan.variant.id in enrichment.variants
        enrich_scores = (
            deps.store.load_enrichment(plan.key, enrichment.version)
            if needs_enrichment and enrichment is not None
            else None
        )
        found += enrichment_issues(
            plan.variant.id,
            required=needs_enrichment,
            enrichment=enrich_scores,
            records=selected,
        )
        if enrich_scores:
            selected = [
                r.model_copy(
                    update={
                        "scores": {
                            **r.scores,
                            **dict(enrich_scores.get(r.sample_id, {})),
                        }
                    }
                )
                for r in selected
            ]
        found += staleness_issues(plan.variant.id, manifest, plan.digest, allow=opts.allow_stale)
        found += run_health_issues(plan.variant.id, selected, thresholds)
        found += gateway_issues(plan.variant.id, manifest, selected, plan.expectations)
        found += pricing_issues(plan.variant.id, selected, deps.pricing)
        loaded[plan.variant.id] = (plan, manifest, selected)
    found += commit_issues(
        {v: m for v, (_, m, _) in loaded.items()}, allow_mixed=opts.allow_mixed_commits
    )
    if blocking(found):
        return None, found

    variants = {
        variant_id: _result(lesson, deps, variant_id, manifest, records)
        for variant_id, (_, manifest, records) in loaded.items()
    }
    measured = dict(variants)
    for s in lesson.slices:
        parent = variants[s.parent]
        records = [r for r in parent.records if r.stratum in s.strata]
        variants[s.id] = _result(lesson, deps, s.id, parent.manifest, records)
    manifests = [m for _, m, _ in loaded.values()]
    datasets = _datasets(lesson, measured)
    converter_engines = _converter_engines(measured)
    provenance = build_provenance(
        manifests,
        models_used(
            [r for _, _, rs in loaded.values() for r in rs],
            manifests,
            lesson.roles,
            converter_engines=converter_engines,
        ),
        datasets,
        [
            *_notes(lesson, measured, deps, opts, found),
            *(
                f"{v}: {p.expectations.note}"
                for v, (p, _, _) in loaded.items()
                if p.expectations.note
            ),
        ],
    )
    results = LessonResults(
        lesson_id=lesson.id,
        variants=variants,
        provenance=provenance,
        metrics=[m.definition for m in lesson.metrics],
    )
    return results, found


def _result(
    lesson: LessonModule[Any, Any, Any],
    deps: Deps,
    variant_id: str,
    manifest: RunManifest,
    records: list[SampleRecord],
) -> VariantResult:
    ctx = AggregationContext(pricing=deps.pricing)
    rep = representative_sample(records)
    return VariantResult(
        variant_id=variant_id,
        sample_size=sum(1 for r in records if r.status == "ok"),
        metrics=aggregate_variant(records, lesson.metrics, ctx),
        diagnostics=variant_diagnostics(
            records,
            lesson.metrics,
            ctx,
            lesson.sample_seed,
            reasoning_off=deps.models.reasoning_off(),
        ),
        trace_url=trace_url(
            deps.langfuse_public_url, deps.langfuse_project_id, rep.trace_id if rep else None
        ),
        manifest=manifest,
        records=records,
    )


def _converter_engines(variants: dict[str, VariantResult]) -> list[str]:
    """Distinct converter engines the variants recorded (EXT-14 provenance)."""
    engines: set[str] = set()
    for v in variants.values():
        for r in v.records:
            out = r.output
            if not isinstance(out, dict):
                continue
            eng = out.get("engine") or out.get("converter_engine")
            if isinstance(eng, str):
                engines.add(eng)
            listed = out.get("engines")
            if isinstance(listed, list):
                engines.update(e for e in listed if isinstance(e, str))
    return sorted(engines)


def _datasets(
    lesson: LessonModule[Any, Any, Any], variants: dict[str, VariantResult]
) -> list[DatasetRef]:
    """Every dataset of the source; `sample_size` counts the distinct measured samples drawn
    from it (0 for a corpus the loader only reads files from)."""
    infos = dataset_infos(lesson.dataset)
    primary = infos[0].name
    used: dict[str, set[str]] = {i.name: set() for i in infos}
    for v in variants.values():
        for r in v.records:
            if r.status == "ok":
                used.setdefault(r.dataset or primary, set()).add(r.sample_id)
    return [
        DatasetRef(
            name=i.name,
            url=i.url,
            license=i.license,
            subset=i.subset,
            sample_size=len(used[i.name]),
            revision=i.revision,
        )
        for i in infos
    ]


def _notes(
    lesson: LessonModule[Any, Any, Any],
    variants: dict[str, VariantResult],
    deps: Deps,
    opts: ExportOptions,
    found: list[LabIssue],
) -> list[str]:
    sizes = sorted({v.sample_size for v in variants.values()})
    n = str(sizes[0]) if len(sizes) == 1 else f"{sizes[0]}-{sizes[-1]}"
    strata = " (stratified)" if lesson.stratify else ""
    notes = [
        f"One pass per sample, n = {n} per step{strata}, seed {lesson.sample_seed}.",
        f"Prices: lab/config/pricing.toml version {deps.pricing.version}.",
        *lesson.notes,
        *(
            f"Step variant {s.id} is {s.parent} restricted to {', '.join(sorted(s.strata))}"
            f" (n = {_slice_n(variants[s.parent].records, s.strata)})."
            for s in lesson.slices
        ),
    ]
    peak = sorted(v.variant_id for v in variants.values() if v.manifest.surcharge_window)
    if peak:
        notes.append(
            f"Started inside a provider surcharge window ({', '.join(peak)}); cost figures use"
            " list prices."
        )
    if opts.allow_stale and any(i.code == codes.RUN_STALE for i in found):
        notes.append("Exported with --allow-stale.")
    if opts.allow_mixed_commits and any(i.code == codes.MIXED_COMMITS for i in found):
        notes.append("Exported with --allow-mixed-commits.")
    return notes


def export_lesson(
    lesson: LessonModule[Any, Any, Any],
    deps: Deps,
    io: ContractIO,
    opts: ExportOptions = ExportOptions(),
    today: dt.date | None = None,
) -> ExportReport:
    report = ExportReport(lesson_id=lesson.id)
    results, found = load_results(lesson, deps, opts)
    report.issues += found
    if results is None:
        return report
    report.results = results

    claims = check_claims([ClaimCheck(c.description, c.holds) for c in lesson.claims], results)
    if results.provenance.placeholder:
        # Fake and replayed numbers are illustrative: claims are reported, not enforced. A
        # placeholder can never be published, and live runs enforce every claim.
        claims = [LabIssue(i.code, i.message, i.variant, blocking=False) for i in claims]
    report.issues += claims

    try:
        built = lesson.build_lesson(results)
    except (ContractViolation, ValidationError) as exc:
        report.issues.append(LabIssue(codes.CONTRACT_INVALID, f"build_lesson: {exc}"))
        return report
    report.lesson = built
    report.issues += verify_measured_numbers(built, results)
    if built.id != lesson.id:
        report.issues.append(
            LabIssue(codes.CONTRACT_INVALID, f"built lesson id '{built.id}' is not '{lesson.id}'")
        )
    catalog_ids = {e.id for t in io.read_catalog().tracks for e in t.lessons}
    if lesson.id not in catalog_ids:
        report.issues.append(
            LabIssue(
                codes.UNKNOWN_LESSON,
                f"'{lesson.id}' is not in {io.lessons_dir / 'catalog.json'}; nothing written",
            )
        )
    if not report.ok or opts.check_only:
        return report

    name = f"{lesson.id}.json"
    previous = io.read_bytes(name)
    io.write_lesson(built)
    contract = io.validate(today or deps.clock.now().date())
    relevant = [i for i in contract if i.file in (name, "catalog.json")]
    errors = [i for i in relevant if i.is_error]
    report.issues += [
        LabIssue(codes.CONTRACT_WARNING, i.render(), blocking=False)
        for i in relevant
        if not i.is_error
    ]
    if errors:
        io.write_bytes(name, previous)
        report.issues += [LabIssue(codes.CONTRACT_INVALID, i.render()) for i in errors]
        return report
    report.written = name
    return report


def _slice_n(records: list[SampleRecord], strata: frozenset[str]) -> int:
    return sum(1 for r in records if r.status == "ok" and r.stratum in strata)
