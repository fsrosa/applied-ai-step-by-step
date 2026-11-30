"""The CLI end to end, offline: `lab run <lesson> --fake` then `lab export`, into a temp tree,
and the written lesson passes `lesson-contract check` exactly as `make contract-check` runs it."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
from lesson_contract import Catalog, Lesson, canonical_json
from lesson_contract.cli import main as lesson_contract
from typer.testing import CliRunner

from lab.adapters.settings import REPO_ROOT
from lab.cli import app
from lab.lessons import REGISTRY
from lab.lessons.demo import LESSON, TITLE

runner = CliRunner()


def _tree(tmp_path: Path, *, with_demo: bool = True) -> list[str]:
    lessons = tmp_path / "lessons"
    lessons.mkdir()
    entries = [
        {"id": LESSON.id, "title": TITLE, "status": "coming_soon"}
        if with_demo
        else {"id": "other-lesson", "title": "Other", "status": "coming_soon"}
    ]
    catalog = {
        "schema_version": 1,
        "tracks": [{"id": "examples", "title": "Examples", "lessons": entries}],
    }
    (lessons / "catalog.json").write_text(canonical_json(Catalog.model_validate(catalog)))
    return [
        "--lessons-dir",
        str(lessons),
        "--cache-dir",
        str(tmp_path / "cache"),
        "--ledger",
        str(tmp_path / "spend.jsonl"),
    ]


def _invoke(*args: str) -> Any:
    return runner.invoke(app, list(args), catch_exceptions=False)


def test_fake_run_then_export_passes_lesson_contract_check(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    ran = _invoke(*paths, "run", LESSON.id, "--fake")
    assert ran.exit_code == 0, ran.output
    assert "complete" in ran.output

    exported = _invoke(*paths, "export", LESSON.id)
    assert exported.exit_code == 0, exported.output
    written = tmp_path / "lessons" / f"{LESSON.id}.json"
    lesson = Lesson.model_validate_json(written.read_text())
    assert lesson.provenance.placeholder is True
    assert written.read_text() == canonical_json(lesson)

    code = lesson_contract(
        [
            "check",
            "--lessons",
            str(tmp_path / "lessons"),
            "--schema",
            str(REPO_ROOT / "contract" / "schema"),
            "--today",
            dt.date.today().isoformat(),
        ]
    )
    assert code == 0
    assert not (tmp_path / "spend.jsonl").exists()  # fake runs never write the ledger


def test_rerun_is_up_to_date_and_report_lists_intervals(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    assert _invoke(*paths, "run", LESSON.id, "--fake").exit_code == 0
    again = _invoke(*paths, "run", LESSON.id, "--fake")
    assert again.exit_code == 0 and "up_to_date" in again.output
    report = _invoke(*paths, "report", LESSON.id)
    assert report.exit_code == 0, report.output
    assert "prompt_json" in report.output and "provenance: placeholder" in report.output


def test_export_without_runs_fails_and_writes_nothing(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    result = _invoke(*paths, "export", LESSON.id)
    assert result.exit_code == 1
    assert not (tmp_path / "lessons" / f"{LESSON.id}.json").exists()


def test_export_refuses_a_lessons_dir_whose_catalog_lacks_the_lesson(tmp_path: Path) -> None:
    paths = _tree(tmp_path, with_demo=False)
    assert _invoke(*paths, "run", LESSON.id, "--fake").exit_code == 0
    result = _invoke(*paths, "export", LESSON.id)
    assert result.exit_code == 1
    assert not (tmp_path / "lessons" / f"{LESSON.id}.json").exists()


def test_publish_refuses_placeholder_numbers(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    _invoke(*paths, "run", LESSON.id, "--fake")
    _invoke(*paths, "export", LESSON.id)
    before = (tmp_path / "lessons" / "catalog.json").read_bytes()
    result = _invoke(*paths, "publish", LESSON.id)
    assert result.exit_code == 1
    assert (tmp_path / "lessons" / "catalog.json").read_bytes() == before


@pytest.mark.filterwarnings("ignore:A test tried to use socket")  # tiktoken falls back offline
def test_estimate_and_dry_run_spend_nothing(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    result = _invoke(*paths, "estimate", LESSON.id, "--list-prices")
    assert result.exit_code == 0, result.output
    assert "estimate US$" in result.output and "US$ list" in result.output
    assert not (tmp_path / "cache" / "runs").exists()


def test_live_run_without_gateway_config_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LITELLM_BASE_URL", "")
    monkeypatch.setenv("LITELLM_MASTER_KEY", "")
    paths = _tree(tmp_path)
    result = runner.invoke(app, [*paths, "run", LESSON.id])
    assert result.exit_code == 1
    assert "LITELLM_BASE_URL" in result.output


def test_unknown_lesson(tmp_path: Path) -> None:
    result = runner.invoke(app, [*_tree(tmp_path), "run", "nope", "--fake"])
    assert result.exit_code == 1 and "unknown lesson" in result.output


def test_registry_is_a_subset_of_the_catalog() -> None:
    catalog = Catalog.model_validate_json((REPO_ROOT / "lessons" / "catalog.json").read_text())
    ids = {e.id for t in catalog.tracks for e in t.lessons}
    assert set(REGISTRY) <= ids
    assert LESSON.id not in ids  # the demo is an example, never a catalog entry


def test_cache_prune_keeps_the_ledger(tmp_path: Path) -> None:
    paths = _tree(tmp_path)
    ledger = tmp_path / "spend.jsonl"
    ledger.write_text("")
    _invoke(*paths, "run", LESSON.id, "--fake")
    result = _invoke(*paths, "cache", "prune", "--yes")
    assert result.exit_code == 0
    assert not (tmp_path / "cache" / "runs").exists() and ledger.exists()
