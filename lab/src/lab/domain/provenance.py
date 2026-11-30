"""Provenance from run manifests (spec §6.5)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Collection, Iterable, Sequence

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import OVERHEAD_ROLES, RunManifest, SampleRecord

NO_COMMIT = "0000000"


def is_placeholder(manifests: Iterable[RunManifest]) -> bool:
    """Real numbers only when every run is live, complete and from a clean tree."""
    items = list(manifests)
    return not items or any(m.mode != "live" or m.dirty or m.status != "complete" for m in items)


def run_date(manifests: Sequence[RunManifest]) -> dt.date:
    finished = [m.finished_at for m in manifests if m.finished_at is not None]
    started = [m.started_at for m in manifests]
    return max(finished or started).date()


def lab_commit(manifests: Sequence[RunManifest]) -> str:
    """The commit of the most recently finished run (export flags mixed commits separately)."""
    latest = max(manifests, key=lambda m: (m.finished_at or m.started_at, m.lab_commit))
    return latest.lab_commit


def models_used(
    records: Iterable[SampleRecord],
    manifests: Sequence[RunManifest],
    lesson_roles: Collection[str],
    *,
    converter_engines: Collection[str] = (),
) -> list[ModelRef]:
    """One `ModelRef` per (role, upstream model) that served a measured call, sorted by role.
    Lesson roles with no measured call (e.g. used only in `prepare`) come from the run config.
    Converter engines (EXT-14) appear as `role="converter"`."""
    pairs = {
        (c.role, c.upstream_model) for r in records for c in r.calls if c.role not in OVERHEAD_ROLES
    }
    seen_roles = {role for role, _ in pairs}
    for m in manifests:
        for role in lesson_roles:
            alias = m.config.roles.get(role)
            if role in seen_roles or alias is None or alias not in m.config.upstreams:
                continue
            pairs.add((role, m.config.upstreams[alias]))
    for engine in converter_engines:
        pairs.add(("converter", engine))
    return [ModelRef(role=role, name=name) for role, name in sorted(pairs)]


def build_provenance(
    manifests: Sequence[RunManifest],
    models: Sequence[ModelRef],
    datasets: Sequence[DatasetRef],
    notes: Sequence[str],
) -> Provenance:
    return Provenance(
        placeholder=is_placeholder(manifests),
        run_date=run_date(manifests),
        lab_commit=lab_commit(manifests),
        models=list(models),
        datasets=list(datasets),
        notes=" ".join(notes) or None,
    )
