"""Export checks E1-E13 (spec §6.4). Pure: they read results, never the filesystem."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from lesson_contract import Lesson

from lab.domain import issues as codes
from lab.domain.cost import missing_prices
from lab.domain.gateway import NO_EXPECTATIONS, GatewayExpectations, cache_namespace
from lab.domain.issues import LabIssue
from lab.domain.types import LessonResults, PricingTable, RunManifest, SampleRecord, ScoreValue


@dataclass(frozen=True)
class HealthThresholds:
    transport_error_rate: float = 0.05
    min_samples_for_rate: int = 20


@dataclass(frozen=True)
class ClaimCheck:
    description: str
    holds: Callable[[LessonResults], bool]


def run_presence_issues(
    variant_id: str, manifest: RunManifest | None, records: Sequence[SampleRecord]
) -> list[LabIssue]:
    """E1: a complete run for the current configuration, covering its whole selected sample."""
    if manifest is None:
        return [
            LabIssue(
                codes.RUN_MISSING,
                "no run for the current configuration; run it first (`lab run`)",
                variant_id,
            )
        ]
    recorded = {r.sample_id for r in records}
    missing = [s for s in manifest.sample_ids if s not in recorded]
    if manifest.status != "complete" or missing:
        return [
            LabIssue(
                codes.RUN_MISSING,
                f"run is {manifest.status} with {len(missing)} of {len(manifest.sample_ids)}"
                " samples missing; resume it first (`lab run`)",
                variant_id,
            )
        ]
    return []


def staleness_issues(
    variant_id: str, manifest: RunManifest, current_source_digest: str, *, allow: bool = False
) -> list[LabIssue]:
    """E2: the variant's code changed since the run without a `version` bump. Blocking unless
    `allow` (then a warning the exporter records in the notes)."""
    if manifest.variant_source_digest == current_source_digest:
        return []
    return [
        LabIssue(
            codes.RUN_STALE,
            "variant source changed since the run without a version bump; bump `version` and"
            " re-run, or pass --allow-stale",
            variant_id,
            blocking=not allow,
        )
    ]


def commit_issues(
    manifests: Mapping[str, RunManifest], *, allow_mixed: bool = False
) -> list[LabIssue]:
    """E3: every run comes from one lab commit (blocking unless `allow_mixed`).
    E4 (warning): live runs from a dirty tree, which keeps the lesson a placeholder."""
    found: list[LabIssue] = []
    commits = {m.lab_commit for m in manifests.values()}
    if len(commits) > 1:
        detail = ", ".join(f"{v}@{m.lab_commit[:7]}" for v, m in sorted(manifests.items()))
        found.append(
            LabIssue(
                codes.MIXED_COMMITS,
                f"runs come from different lab commits ({detail}); re-run or pass"
                " --allow-mixed-commits",
                blocking=not allow_mixed,
            )
        )
    for variant_id, m in sorted(manifests.items()):
        if m.mode == "live" and m.dirty:
            found.append(
                LabIssue(
                    codes.DIRTY_RUN,
                    "live run made from a dirty lab/ or contract/ tree; the lesson stays a"
                    " placeholder until it is re-run from a clean commit",
                    variant_id,
                    blocking=False,
                )
            )
    return found


def run_health_issues(
    variant_id: str, records: Sequence[SampleRecord], thresholds: HealthThresholds
) -> list[LabIssue]:
    """E5: no crashed samples, transport error rate within the threshold."""
    found: list[LabIssue] = []
    crashes = [r for r in records if r.status == "crash"]
    if crashes:
        first = crashes[0]
        found.append(
            LabIssue(
                codes.RUN_UNHEALTHY,
                f"{len(crashes)} crashed sample(s), e.g. {first.sample_id}: {first.error}",
                variant_id,
            )
        )
    rate = transport_error_rate(records)
    if (
        rate is not None
        and len(records) >= thresholds.min_samples_for_rate
        and rate > thresholds.transport_error_rate
    ):
        found.append(
            LabIssue(
                codes.RUN_UNHEALTHY,
                f"transport error rate {rate:.1%} is above {thresholds.transport_error_rate:.0%}",
                variant_id,
            )
        )
    if not any(r.status == "ok" for r in records):
        found.append(LabIssue(codes.RUN_UNHEALTHY, "no successful samples", variant_id))
    return found


def transport_error_rate(records: Sequence[SampleRecord]) -> float | None:
    if not records:
        return None
    return sum(1 for r in records if r.status == "transport_error") / len(records)


def gateway_issues(
    variant_id: str,
    manifest: RunManifest,
    records: Sequence[SampleRecord],
    expectations: GatewayExpectations = NO_EXPECTATIONS,
) -> list[LabIssue]:
    """E11: a call served by another model than its alias resolves to (gateway fallback).
    E12: a call answered from the gateway cache. Only a covered call (`expect=True`) of a
    variant that declares the behaviour may do either: a fallback to an upstream of
    `fallback_to` that the gateway reports as a fallback, or a hit in the lab's own cache
    namespace for this run."""
    upstreams = manifest.config.upstreams
    fallbacks = {upstreams[a] for a in expectations.fallback_to if a in upstreams}
    namespace = cache_namespace(manifest.config_hash)
    found: list[LabIssue] = []
    mismatched: list[str] = []
    cached = 0
    for r in records:
        for c in r.calls:
            if c.error is not None:
                continue
            expected = upstreams.get(c.alias)
            declared_fallback = (
                c.covered and c.attempted_fallbacks >= 1 and c.upstream_model in fallbacks
            )
            if expected is not None and c.upstream_model != expected and not declared_fallback:
                mismatched.append(f"{r.sample_id}: {c.alias} served by {c.upstream_model}")
            declared_hit = c.covered and expectations.cache and c.cache_namespace == namespace
            cached += c.cache_hit and not declared_hit
    if mismatched:
        found.append(
            LabIssue(
                codes.MODEL_MISMATCH,
                f"{len(mismatched)} call(s) served by an unexpected model, e.g. {mismatched[0]}",
                variant_id,
            )
        )
    if cached:
        found.append(
            LabIssue(
                codes.GATEWAY_CACHE_HIT,
                f"{cached} measured call(s) were answered from the gateway cache",
                variant_id,
            )
        )
    return found


def pricing_issues(
    variant_id: str, records: Sequence[SampleRecord], pricing: PricingTable
) -> list[LabIssue]:
    """E10: every upstream model that served a call has a price."""
    missing = sorted(missing_prices(records, pricing))
    if not missing:
        return []
    return [
        LabIssue(
            codes.PRICING_MISSING,
            f"no price in pricing.toml for: {', '.join(missing)}",
            variant_id,
        )
    ]


def enrichment_issues(
    variant_id: str,
    *,
    required: bool,
    enrichment: Mapping[str, Mapping[str, ScoreValue]] | None,
    records: Sequence[SampleRecord],
) -> list[LabIssue]:
    """E13: a listed enrichment variant must have scores for every cached ok sample."""
    if not required:
        return []
    if enrichment is None:
        return [
            LabIssue(
                codes.ENRICHMENT_MISSING,
                "no enrichment for the cached records; run `lab enrich` (or `lab run`)",
                variant_id,
            )
        ]
    missing = [r.sample_id for r in records if r.status == "ok" and r.sample_id not in enrichment]
    if not missing:
        return []
    return [
        LabIssue(
            codes.ENRICHMENT_MISSING,
            f"enrichment missing for {len(missing)} sample(s), e.g. {missing[0]}; run `lab enrich`",
            variant_id,
        )
    ]


def check_claims(claims: Sequence[ClaimCheck], results: LessonResults) -> list[LabIssue]:
    """E6: every qualitative statement the narrative makes holds on the measured results."""
    found: list[LabIssue] = []
    for claim in claims:
        try:
            ok = claim.holds(results)
        except Exception as exc:  # a claim over a missing metric is a failed claim
            found.append(
                LabIssue(
                    codes.CLAIM_FAILED,
                    f"claim '{claim.description}' could not be evaluated: {exc!r}",
                )
            )
            continue
        if not ok:
            found.append(
                LabIssue(
                    codes.CLAIM_FAILED,
                    f"claim '{claim.description}' does not hold for the measured results;"
                    " revise the narrative",
                )
            )
    return found


def verify_measured_numbers(lesson: Lesson, results: LessonResults) -> list[LabIssue]:
    """E7: every non-null step metric equals the measurement of the step's variant, and the
    measurement's sample size is the variant's. E8: provenance is the measured one."""
    found: list[LabIssue] = []
    if lesson.provenance != results.provenance:
        found.append(
            LabIssue(
                codes.PROVENANCE_ALTERED,
                "lesson.provenance differs from the measured provenance; build the lesson with"
                " provenance=results.provenance",
            )
        )
    for step in lesson.steps:
        if step.measurement is None:
            continue
        variant = results.variants.get(step.measurement.variant)
        if variant is None:
            found.append(
                LabIssue(
                    codes.RUN_MISSING,
                    f"step '{step.id}' names variant '{step.measurement.variant}', which has no"
                    " results; run it first",
                    step.measurement.variant,
                )
            )
            continue
        if step.measurement.sample_size != variant.sample_size:
            found.append(
                LabIssue(
                    codes.NUMBER_NOT_MEASURED,
                    f"step '{step.id}' states sample size {step.measurement.sample_size}, "
                    f"measured {variant.sample_size}",
                    variant.variant_id,
                )
            )
        for metric_id, value in step.metrics.items():
            if value is None:
                continue
            measured = variant.metrics.get(metric_id)
            if measured is None or value != measured:
                found.append(
                    LabIssue(
                        codes.NUMBER_NOT_MEASURED,
                        f"step '{step.id}' metric '{metric_id}' is {value!r}, measured "
                        f"{measured!r}",
                        variant.variant_id,
                    )
                )
    return found
