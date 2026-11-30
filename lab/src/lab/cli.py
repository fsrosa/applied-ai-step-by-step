"""`lab`: the command-line interface (spec §6). Thin: parse, wire (`lab.wiring`), render.

Exit codes: 0 ok; 1 usage, configuration or export errors; 2 run refused or aborted by the
budget guard (or a replay cassette miss); 3 unhealthy (transport errors, doctor failures).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import shutil
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Any

import httpx
import typer
from rich.console import Console
from rich.table import Table

from lab import wiring
from lab.adapters.dataset_lock import TomlDatasetLock
from lab.adapters.hf_dataset import DatasetSources
from lab.adapters.result_store import FsResultStore
from lab.adapters.settings import Settings, load_settings
from lab.adapters.spend_ledger import JsonlSpendLedger, RunLockedError
from lab.domain.budget import ledger_total
from lab.domain.issues import LabIssue
from lab.lesson_api import dataset_infos
from lab.lessons import EXAMPLES, REGISTRY, UnknownLessonError, is_example, resolve
from lab.orchestration import datasets as ds
from lab.orchestration.deps import ConfigError, plan_variants
from lab.orchestration.export import ExportOptions, export_lesson
from lab.orchestration.publish import publish_lesson
from lab.orchestration.report import lesson_report
from lab.orchestration.runner import RunOptions, RunRefusedError, RunSummary, run_lesson

app = typer.Typer(
    no_args_is_help=True, add_completion=False, help="Measure lessons offline or live."
)
datasets_app = typer.Typer(no_args_is_help=True, help="Fetch, verify and lock lesson datasets.")
cache_app = typer.Typer(no_args_is_help=True, help="Inspect and prune the run cache.")
app.add_typer(datasets_app, name="datasets")
app.add_typer(cache_app, name="cache")

console = Console(highlight=False)
err = Console(stderr=True, highlight=False)

LessonArg = Annotated[str, typer.Argument(help="Lesson id (see `lab list`).")]
VariantOpt = Annotated[
    list[str] | None, typer.Option("--variant", "-v", help="Only these variants (repeatable).")
]
SampleOpt = Annotated[int | None, typer.Option(help="Samples per variant (seeded prefix).")]


class _State:
    overrides = wiring.Overrides()
    _settings: Settings | None = None

    def settings(self) -> Settings:
        if self._settings is None:
            try:
                self._settings = load_settings()
            except (ValueError, OSError) as exc:
                _fail(f"configuration: {exc}")
        assert self._settings is not None
        return self._settings


state = _State()


def _fail(message: str, code: int = 1) -> None:
    err.print(f"[red]error:[/red] {message}")
    raise typer.Exit(code)


def _lesson(lesson_id: str) -> Any:
    try:
        return resolve(lesson_id)
    except UnknownLessonError as exc:
        _fail(str(exc.args[0]))


def _issues(issues: list[LabIssue]) -> None:
    for issue in issues:
        color = "red" if issue.blocking else "yellow"
        err.print(f"[{color}]{issue.render()}[/{color}]")


@app.callback()
def main(
    lessons_dir: Annotated[
        Path | None, typer.Option(help="Lessons directory (default: <repo>/lessons).")
    ] = None,
    cache_dir: Annotated[Path | None, typer.Option(help="Run cache (default: lab/.cache).")] = None,
    ledger: Annotated[
        Path | None, typer.Option(help="Spend ledger (default: lab/spend.jsonl).")
    ] = None,
) -> None:
    state.overrides = wiring.Overrides(lessons_dir=lessons_dir, cache_dir=cache_dir, ledger=ledger)
    state._settings = None


@app.command("list")
def list_lessons() -> None:
    """Registered lessons, their variants, and what the cache holds for each."""
    s = state.settings()
    deps = wiring.offline_deps(s, state.overrides)
    table = Table("lesson", "variant", "config", "cached", "mode", "status")
    for lesson in [*REGISTRY.values(), *EXAMPLES.values()]:
        name = lesson.id + (" (example)" if is_example(lesson.id) else "")
        for plan in plan_variants(lesson, deps):
            stored = deps.store.load(plan.key)
            if stored is None:
                table.add_row(name, plan.variant.id, plan.key.config_hash, "0", "-", "not run")
            else:
                m, records = stored
                table.add_row(
                    name, plan.variant.id, plan.key.config_hash, str(len(records)), m.mode, m.status
                )
            name = ""
    console.print(table)


@app.command()
def doctor(
    probe: Annotated[
        bool, typer.Option(help="Send tiny paid requests per alias (recorded in the ledger).")
    ] = False,
) -> None:
    """Check config, budget, gateway, Langfuse, datasets and services; say what each gap blocks."""
    from lab.doctor import run_doctor

    report = asyncio.run(run_doctor(state.settings(), with_probe=probe))
    colors = {"ok": "green", "warn": "yellow", "fail": "red", "skip": "dim"}
    for c in report.checks:
        console.print(
            f"[{colors[c.status]}]{c.status:>4}[/{colors[c.status]}]  {c.name}: {c.detail}"
        )
    raise typer.Exit(report.exit_code)


@app.command()
def budget() -> None:
    """Spend so far against the caps, from lab/spend.jsonl."""
    s = state.settings()
    entries = JsonlSpendLedger(state.overrides.ledger_path(s)).entries()
    by_lesson: dict[str, float] = defaultdict(float)
    for e in entries:
        by_lesson[f"{e.lesson} ({e.kind})"] += e.usd
    table = Table("lesson (kind)", "US$")
    for name, usd in sorted(by_lesson.items()):
        table.add_row(name, f"{usd:.4f}")
    console.print(table)
    total = ledger_total(entries)
    console.print(
        f"total US$ {total:.4f} of US$ {s.lab.total_max_usd:.2f}"
        f" (US$ {max(s.lab.total_max_usd - total, 0):.4f} left); per run US$ {s.lab.max_usd:.2f};"
        f" token cap {s.lab.max_tokens:,} per run"
    )


def _render_estimate(summary: RunSummary, list_prices: bool) -> None:
    est = summary.estimate
    if est is None:
        return
    cols = ["line", "samples", "prompt tok", "completion tok", "US$"]
    if list_prices:
        cols.append("US$ list")
    table = Table(*cols)
    for line in est.lines:
        row = [
            line.label,
            str(line.samples),
            f"{line.prompt_tokens:,}",
            f"{line.completion_tokens:,}",
            f"{line.usd:.4f}",
        ]
        if list_prices:
            row.append(f"{line.list_usd:.4f}" if line.list_usd is not None else "-")
        table.add_row(*row)
    console.print(table)
    tail = (
        f" (list prices US$ {est.list_total_usd:.4f})" if list_prices and est.list_total_usd else ""
    )
    console.print(
        f"estimate US$ {est.total_usd:.4f} incl. safety factor {est.safety_factor:g},"
        f" {est.total_tokens:,} tokens{tail}"
    )
    for warning in summary.warnings:
        err.print(f"[yellow]warning: {warning}[/yellow]")


def _render_run(summary: RunSummary, mode: str) -> None:
    table = Table(
        "variant", "config", "selected", "cached", "measured", "transport err", "crash", "status"
    )
    for v in summary.variants:
        table.add_row(
            v.variant_id,
            v.config_hash,
            str(v.selected),
            str(v.cached_before),
            str(v.measured),
            str(v.transport_errors),
            str(v.crashes),
            v.status,
        )
    console.print(table)
    if summary.status != "dry_run":
        for warning in summary.warnings:
            err.print(f"[yellow]warning: {warning}[/yellow]")
        spent = (
            f"spent US$ {summary.spent_usd:.4f}"
            if mode == "live"
            else f"simulated US$ {summary.spent_usd:.4f} ({mode}, not in the ledger)"
        )
        console.print(
            f"status {summary.status}; {spent};"
            f" ledger US$ {summary.ledger_total_usd:.4f} of US$ {summary.total_cap_usd:.2f}"
        )
    if summary.reason:
        (err if summary.exit_code else console).print(summary.reason)


@app.command()
def estimate(
    lesson_id: LessonArg,
    sample: SampleOpt = None,
    variant: VariantOpt = None,
    max_usd: Annotated[float | None, typer.Option(help="Per-run cap to check against.")] = None,
    list_prices: Annotated[
        bool, typer.Option(help="Also price at undiscounted list prices.")
    ] = False,
) -> None:
    """Token and US$ estimate for a live run of the samples not cached yet. No network."""
    lesson = _lesson(lesson_id)
    deps = wiring.offline_deps(state.settings(), state.overrides)
    opts = RunOptions(sample=sample, variants=variant, max_usd=max_usd, dry_run=True)
    summary = _run(lesson, opts, deps)
    _render_estimate(summary, list_prices)
    if summary.reason:
        err.print(f"[yellow]{summary.reason}[/yellow]")


def _run(lesson: Any, opts: RunOptions, deps: Any) -> RunSummary:
    try:
        return asyncio.run(run_lesson(lesson, opts, deps))
    except RunRefusedError as exc:
        _fail(str(exc), 2)
    except RunLockedError as exc:
        _fail(str(exc), 2)
    except (ConfigError, ds.DatasetError) as exc:
        _fail(str(exc), 1)
    raise AssertionError("unreachable")


@app.command()
def run(
    lesson_id: LessonArg,
    fake: Annotated[
        bool, typer.Option(help="Offline preview with the lesson's fake responder.")
    ] = False,
    offline: Annotated[bool, typer.Option(help="Replay recorded cassettes (no network).")] = False,
    sample: SampleOpt = None,
    variant: VariantOpt = None,
    max_usd: Annotated[float | None, typer.Option(help="Per-run cap (<= the total cap).")] = None,
    force: Annotated[
        bool, typer.Option(help="Let a fake/replay run replace live results.")
    ] = False,
    sequential: Annotated[
        bool, typer.Option(help="Variant by variant instead of interleaved.")
    ] = False,
    concurrency: Annotated[int | None, typer.Option(help="Parallel samples.")] = None,
    dry_run: Annotated[bool, typer.Option(help="Estimate only.")] = False,
    record_cassettes: Annotated[
        bool, typer.Option(help="Live: record the first samples as replay cassettes.")
    ] = False,
    allow_peak: Annotated[
        bool,
        typer.Option(help="Live: start inside a provider surcharge window (the run is marked)."),
    ] = False,
) -> None:
    """Measure every variant of a lesson on its seeded sample (cached samples are reused)."""
    if fake and offline:
        _fail("--fake and --offline are exclusive")
    if record_cassettes and (fake or offline):
        _fail("--record-cassettes needs a live run")
    lesson = _lesson(lesson_id)
    s = state.settings()
    opts = RunOptions(
        sample=sample,
        variants=variant,
        concurrency=concurrency,
        max_usd=max_usd,
        force=force,
        sequential=sequential,
        dry_run=dry_run,
        allow_peak=allow_peak,
    )
    if fake or offline:
        deps = (wiring.fake_deps if fake else wiring.replay_deps)(s, state.overrides, lesson)
        if fake and lesson.fake_responder is None:
            _fail(f"{lesson.id} has no fake_responder; use --offline or a live run")
        summary = _run(lesson, opts, deps)
    else:
        summary = asyncio.run(_live(lesson, opts, s, record_cassettes))
    if dry_run:
        _render_estimate(summary, list_prices=False)
    _render_run(summary, "fake" if fake else "replay" if offline else "live")
    raise typer.Exit(summary.exit_code)


async def _live(lesson: Any, opts: RunOptions, s: Settings, record: bool) -> RunSummary:
    async with httpx.AsyncClient(timeout=s.lab.timeout_s) as http:
        try:
            deps = wiring.live_deps(s, state.overrides, lesson, record_cassettes=record, http=http)
            return await run_lesson(lesson, opts, deps)
        except RunRefusedError as exc:
            _fail(str(exc), 2)
        except RunLockedError as exc:
            _fail(str(exc), 2)
        except (ConfigError, ds.DatasetError) as exc:
            _fail(str(exc), 1)
        except httpx.HTTPError as exc:
            _fail(f"gateway: {exc} (see `lab doctor`)", 3)
    raise AssertionError("unreachable")


@app.command()
def convert(lesson_id: LessonArg) -> None:
    """Convert every document a lesson lists, into the on-disk conversion cache (EXT-14)."""
    from lab.adapters.converters import CachedConverter, DoclingServeConverter, PypdfTextExtractor
    from lab.domain.conversion import ConversionMissing
    from lab.orchestration.convert import convert_lesson

    lesson = _lesson(lesson_id)
    if lesson.documents is None:
        _fail(f"{lesson.id} has no documents() hook")
    s = state.settings()
    cache = state.overrides.cache(s)
    converters: dict[str, Any] = {"pypdf": PypdfTextExtractor()}
    # Match DOCLING_SERVE_MAX_SYNC_WAIT (infra compose); large OCR PDFs need >5 min.
    converters["docling"] = (
        DoclingServeConverter(s.env.docling_url, timeout_s=3600.0) if s.env.docling_url else None
    )
    cached = CachedConverter(
        FsResultStore(cache).conversions_dir(), converters, lesson_id=lesson.id
    )
    deps = wiring.offline_deps(s, state.overrides)
    try:
        summary = asyncio.run(convert_lesson(lesson, deps.fetcher, cached))
    except ConversionMissing as exc:
        _fail(str(exc), 1)
    except (ConfigError, ds.DatasetError) as exc:
        _fail(str(exc), 1)
    console.print(
        f"converted {summary.converted} document(s), reused {summary.cached},"
        f" total CPU {summary.elapsed_ms:.0f} ms"
    )


@app.command()
def enrich(
    lesson_id: LessonArg,
    variant: VariantOpt = None,
) -> None:
    """Re-run post-run enrichment from Langfuse (EXT-16). Export never calls the network."""
    from lab.orchestration.runner import enrich_lesson

    lesson = _lesson(lesson_id)
    if lesson.enrichment is None:
        _fail(f"{lesson.id} has no enrichment hook")
    s = state.settings()
    if s.env.langfuse_configured:
        deps = wiring.live_deps(s, state.overrides, lesson)
    else:
        deps = wiring.fake_deps(s, state.overrides, lesson)
    try:
        asyncio.run(enrich_lesson(lesson, deps, variants=variant))
    except ConfigError as exc:
        _fail(str(exc), 1)
    console.print(f"enriched {lesson.id}")


@app.command()
def report(lesson_id: LessonArg) -> None:
    """Metrics, 95% intervals and warnings per variant, from the cache."""
    lesson = _lesson(lesson_id)
    rep = lesson_report(lesson, wiring.offline_deps(state.settings(), state.overrides))
    _issues(rep.issues)
    if rep.results is None:
        raise typer.Exit(1)
    metric_ids = [m.id for m in lesson.metrics]
    table = Table("variant", "n", *metric_ids)
    for vid, v in rep.results.variants.items():
        raw = v.diagnostics.get("intervals")
        intervals = raw if isinstance(raw, dict) else {}
        cells = []
        for m in metric_ids:
            value = v.metrics.get(m)
            ci = intervals.get(m)
            text = "-" if value is None else f"{value:.4g}"
            if isinstance(ci, list) and len(ci) == 2:
                lo, hi = ci
                if isinstance(lo, int | float) and isinstance(hi, int | float):
                    text += f" [{lo:.3g}, {hi:.3g}]"
            cells.append(text)
        table.add_row(vid, str(v.sample_size), *cells)
    console.print(table)
    for vid, v in rep.results.variants.items():
        warnings = v.diagnostics.get("warnings")
        for w in warnings if isinstance(warnings, list) else []:
            console.print(f"[yellow]{vid}: {w}[/yellow]")
    for line in rep.overlaps:
        console.print(f"[yellow]{line}[/yellow]")
    placeholder = rep.results.provenance.placeholder
    console.print(f"provenance: {'placeholder' if placeholder else 'live'}")


@app.command("export")
def export_cmd(
    lesson_id: LessonArg,
    check_only: Annotated[bool, typer.Option(help="Run every check, write nothing.")] = False,
    allow_stale: Annotated[
        bool, typer.Option(help="Accept runs of changed variant code (noted).")
    ] = False,
    allow_mixed_commits: Annotated[
        bool, typer.Option(help="Accept variants run at different commits (noted).")
    ] = False,
) -> None:
    """Write lessons/<id>.json from cached runs (canonical, contract-validated). No network."""
    lesson = _lesson(lesson_id)
    s = state.settings()
    rep = export_lesson(
        lesson,
        wiring.offline_deps(s, state.overrides),
        wiring.contract_io(s, state.overrides),
        ExportOptions(
            check_only=check_only, allow_stale=allow_stale, allow_mixed_commits=allow_mixed_commits
        ),
        today=dt.date.today(),
    )
    _issues(rep.issues)
    if not rep.ok:
        raise typer.Exit(1)
    if rep.written:
        kind = "placeholder" if rep.lesson and rep.lesson.provenance.placeholder else "live"
        console.print(f"wrote {state.overrides.lessons(s) / rep.written} ({kind} numbers)")
    else:
        console.print("checks passed; nothing written (--check-only)")


def _publish(lesson_id: str, status: Any) -> None:
    s = state.settings()
    issues = publish_lesson(
        lesson_id, status, wiring.contract_io(s, state.overrides), dt.date.today()
    )
    _issues(issues)
    if any(i.blocking for i in issues):
        raise typer.Exit(1)
    console.print(f"{lesson_id}: {status}")


@app.command()
def publish(lesson_id: LessonArg) -> None:
    """Mark a lesson `ready` in the catalog (refuses placeholder numbers)."""
    _publish(lesson_id, "ready")


@app.command()
def unpublish(lesson_id: LessonArg) -> None:
    """Mark a lesson `coming_soon` in the catalog."""
    _publish(lesson_id, "coming_soon")


async def _dataset(action: ds.DatasetAction, lesson_id: str) -> None:
    lesson = _lesson(lesson_id)
    s = state.settings()
    infos = [i for i in dataset_infos(lesson.dataset) if i.files]
    if not infos:
        console.print(f"{lesson_id}: inline dataset, nothing to {action}")
        return
    sources = DatasetSources(state.overrides.cache(s) / "datasets", s.env.hf_token)
    lock = TomlDatasetLock(s.paths.datasets_lock)
    try:
        async for rep in ds.for_each_dataset(action, infos, sources, lock):
            for name, sha in sorted(rep.files.items()):
                console.print(f"{sha[:12]}  {name}")
            console.print(
                f"{rep.source}: {action} ok" + ("" if rep.locked else " (not locked yet)")
            )
    except (ds.DatasetError, FileNotFoundError) as exc:
        _fail(str(exc))


@datasets_app.command("fetch")
def datasets_fetch(lesson_id: LessonArg) -> None:
    """Admit the source (public, license), download, verify against the lock."""
    asyncio.run(_dataset("fetch", lesson_id))


@datasets_app.command("verify")
def datasets_verify(lesson_id: LessonArg) -> None:
    """Check cached files against lab/datasets.lock.toml (no network)."""
    asyncio.run(_dataset("verify", lesson_id))


@datasets_app.command("lock")
def datasets_lock(lesson_id: LessonArg) -> None:
    """Pin the revision and file checksums in lab/datasets.lock.toml."""
    asyncio.run(_dataset("lock", lesson_id))


@cache_app.command("ls")
def cache_ls() -> None:
    """Cached runs: lesson, variant, config hash, mode, status, samples."""
    s = state.settings()
    deps = wiring.offline_deps(s, state.overrides)
    table = Table("lesson", "variant", "config", "mode", "status", "samples", "commit")
    for key in deps.store.run_keys():
        stored = deps.store.load(key)
        if stored is None:
            continue
        m, records = stored
        table.add_row(
            key.lesson_id,
            key.variant_id,
            key.config_hash,
            m.mode,
            m.status,
            str(len(records)),
            m.lab_commit[:7] + ("+dirty" if m.dirty else ""),
        )
    console.print(table)


@cache_app.command("prune")
def cache_prune(
    lesson_id: Annotated[str | None, typer.Argument(help="Only this lesson.")] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask.")] = False,
) -> None:
    """Delete cached runs and artifacts. The spend ledger is never touched."""
    s = state.settings()
    cache = state.overrides.cache(s)
    targets = (
        [cache / "runs" / lesson_id, cache / "artifacts" / lesson_id]
        if lesson_id
        else [cache / "runs", cache / "artifacts"]
    )
    targets = [t for t in targets if t.exists()]
    if not targets:
        console.print("nothing to prune")
        return
    if not yes and not typer.confirm(f"delete {', '.join(map(str, targets))}?"):
        raise typer.Exit(1)
    for t in targets:
        shutil.rmtree(t)
    console.print(f"pruned {len(targets)} directories (ledger kept)")


if __name__ == "__main__":
    app()
