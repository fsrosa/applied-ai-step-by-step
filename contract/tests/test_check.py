"""`check`, `fmt` and the CLI against realistic lessons/ trees on disk."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from conftest import CONTRACT_DIR, FIXTURE_PATH, TODAY, minimal_lesson_data

from lesson_contract import Catalog, Lesson, canonical_json, validate_repository
from lesson_contract import issues as codes
from lesson_contract.check import run_check
from lesson_contract.cli import main
from lesson_contract.fmt import run_fmt

LESSON_ID = "flight-search-extraction"


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A valid repo: one ready lesson with measured numbers, one coming soon, fresh schemas."""
    lessons = tmp_path / "lessons"
    lessons.mkdir()
    shutil.copytree(CONTRACT_DIR / "schema", tmp_path / "schema")
    lesson = Lesson.model_validate(minimal_lesson_data(), context={"today": TODAY})
    catalog = Catalog.model_validate(
        {
            "schema_version": 1,
            "tracks": [
                {
                    "id": "foundations",
                    "title": "Foundations",
                    "summary": None,
                    "lessons": [
                        {"id": LESSON_ID, "title": lesson.title, "status": "ready"},
                        {"id": "evals-in-ci", "title": "Evals in CI", "status": "coming_soon"},
                    ],
                }
            ],
        }
    )
    (lessons / f"{LESSON_ID}.json").write_text(canonical_json(lesson), encoding="utf-8")
    (lessons / "catalog.json").write_text(canonical_json(catalog), encoding="utf-8")
    return tmp_path


def check(tree: Path) -> list[tuple[str, str]]:
    return [(i.file, i.code) for i in run_check(tree / "lessons", tree / "schema", TODAY)]


def test_a_valid_tree_passes(tree: Path) -> None:
    assert check(tree) == []


def test_an_unlisted_lesson_file_is_an_orphan(tree: Path) -> None:
    shutil.copy(FIXTURE_PATH, tree / "lessons" / "structured-outputs-tool-calling.json")
    assert check(tree) == [("structured-outputs-tool-calling.json", codes.ORPHAN_LESSON_FILE)]


def test_a_stale_schema_is_caught(tree: Path) -> None:
    schema = tree / "schema" / "lesson.schema.json"
    schema.write_text(schema.read_text(encoding="utf-8").replace('"Lesson"', '"OldLesson"'))
    assert check(tree) == [(str(schema), codes.SCHEMA_STALE)]


def test_a_missing_schema_is_stale(tree: Path) -> None:
    (tree / "schema" / "catalog.schema.json").unlink()
    assert [code for _, code in check(tree)] == [codes.SCHEMA_STALE]


def test_a_hand_edited_lesson_is_not_canonical(tree: Path) -> None:
    path = tree / "lessons" / f"{LESSON_ID}.json"
    path.write_text(json.dumps(json.loads(path.read_text()), indent=4) + "\n")
    assert check(tree) == [(f"{LESSON_ID}.json", codes.NOT_CANONICAL)]


def test_malformed_json_is_reported_and_blocks_the_ready_lesson(tree: Path) -> None:
    path = tree / "lessons" / f"{LESSON_ID}.json"
    path.write_text(path.read_text()[:-10])
    assert check(tree) == [
        (f"{LESSON_ID}.json", codes.INVALID_JSON),
        ("catalog.json", codes.READY_LESSON_INVALID),
    ]


def test_rule_violations_are_reported_per_file(tree: Path) -> None:
    path = tree / "lessons" / f"{LESSON_ID}.json"
    data = json.loads(path.read_text())
    data["steps"][0]["scene"]["entities"][1]["col"] = 9
    data["provenance"]["run_date"] = "2030-01-01"
    path.write_text(json.dumps(data, indent=2) + "\n")
    assert check(tree) == [
        (f"{LESSON_ID}.json", codes.ENTITY_OUT_OF_BOUNDS),
        (f"{LESSON_ID}.json", codes.RUN_DATE_IN_FUTURE),
        ("catalog.json", codes.READY_LESSON_INVALID),
    ]


def test_a_ready_placeholder_lesson_is_accepted(tree: Path) -> None:
    path = tree / "lessons" / f"{LESSON_ID}.json"
    path.write_text(path.read_text().replace('"placeholder": false', '"placeholder": true'))
    assert check(tree) == []


def test_a_missing_catalog_is_reported(tree: Path) -> None:
    (tree / "lessons" / "catalog.json").unlink()
    assert check(tree) == [("catalog.json", codes.CATALOG_MISSING)]


def test_the_lab_can_validate_lessons_without_caring_about_generated_schemas(tree: Path) -> None:
    shutil.rmtree(tree / "schema")
    assert run_check(tree / "lessons", None, TODAY) == []
    assert validate_repository(tree / "lessons", TODAY) == []


def test_validating_without_schemas_still_catches_broken_lessons(tree: Path) -> None:
    (tree / "schema" / "lesson.schema.json").write_text("{}")
    path = tree / "lessons" / f"{LESSON_ID}.json"
    path.write_text(path.read_text().replace('"placeholder": false', '"placeholder": "maybe"'))

    assert [(i.file, i.code) for i in validate_repository(tree / "lessons", TODAY)] == [
        (f"{LESSON_ID}.json", codes.INVALID_SHAPE),
        ("catalog.json", codes.READY_LESSON_INVALID),
    ]
    assert [i.code for i in run_check(tree / "lessons", None, TODAY)] == [
        codes.INVALID_SHAPE,
        codes.READY_LESSON_INVALID,
    ]


def test_fmt_rewrites_valid_files_and_leaves_invalid_ones_untouched(tree: Path) -> None:
    lessons = tree / "lessons"
    valid = lessons / f"{LESSON_ID}.json"
    canonical = valid.read_text()
    valid.write_text(json.dumps(json.loads(canonical), indent=4, sort_keys=True))
    broken = lessons / "broken.json"
    broken.write_text('{"schema_version": 1}')

    result = run_fmt(lessons, TODAY)

    assert result.rewritten == [valid]
    assert valid.read_text() == canonical
    assert broken.read_text() == '{"schema_version": 1}'
    assert {(i.file, i.code) for i in result.issues} == {("broken.json", codes.INVALID_SHAPE)}


def test_cli_check_prints_one_line_per_issue_and_fails(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.copy(FIXTURE_PATH, tree / "lessons" / "orphan.json")
    argv = [
        "check",
        "--lessons",
        str(tree / "lessons"),
        "--schema",
        str(tree / "schema"),
        "--today",
        TODAY.isoformat(),
    ]

    assert main(argv) == 1
    err = capsys.readouterr().err.splitlines()
    assert "orphan.json: orphan_lesson_file: lesson file is not listed in catalog.json" in err
    assert "orphan.json: lesson_id_filename_mismatch at id: lesson id " in "\n".join(err)


def test_cli_check_passes_on_a_valid_tree(tree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = [
        "check",
        "--lessons",
        str(tree / "lessons"),
        "--schema",
        str(tree / "schema"),
        "--today",
        TODAY.isoformat(),
    ]
    assert main(argv) == 0
    assert "all checks passed" in capsys.readouterr().out


def _add_crossing_link(tree: Path) -> None:
    path = tree / "lessons" / f"{LESSON_ID}.json"
    data = json.loads(path.read_text())
    data["steps"][0]["scene"]["links"].append(
        {
            "id": "user-llm",
            "source": "user",
            "target": "llm",
            "label": None,
            "style": "dashed",
            "arrow": "end",
        }
    )
    lesson = Lesson.model_validate(data, context={"today": TODAY})
    path.write_text(canonical_json(lesson))


def test_check_reports_layout_warnings_alongside_errors(tree: Path) -> None:
    _add_crossing_link(tree)
    found = run_check(tree / "lessons", tree / "schema", TODAY)
    assert [(i.file, i.code, i.severity) for i in found] == [
        (f"{LESSON_ID}.json", codes.LINK_CROSSES_ENTITY, "warning")
    ]


def test_cli_check_prints_warnings_but_passes_when_there_are_no_errors(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_crossing_link(tree)
    argv = ["check", "--lessons", str(tree / "lessons"), "--schema", str(tree / "schema")]

    assert main([*argv, "--today", TODAY.isoformat()]) == 0
    out = capsys.readouterr()
    assert (
        f"{LESSON_ID}.json: warning: link_crosses_entity at steps[0].scene.links[2]: "
        "link 'user-llm' passes through entity 'app' at (1, 0)"
    ) in out.err.splitlines()
    assert "all checks passed (1 warning(s))" in out.out


def test_cli_check_fails_when_errors_come_with_warnings(
    tree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _add_crossing_link(tree)
    shutil.copy(FIXTURE_PATH, tree / "lessons" / "orphan.json")
    argv = ["check", "--lessons", str(tree / "lessons"), "--schema", str(tree / "schema")]

    assert main([*argv, "--today", TODAY.isoformat()]) == 1
    assert "error(s), 1 warning(s)" in capsys.readouterr().err


def test_cli_schema_writes_both_schemas(tmp_path: Path) -> None:
    assert main(["schema", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "catalog.schema.json",
        "lesson.schema.json",
    ]
    assert run_check(tmp_path / "missing-lessons", tmp_path, TODAY)[0].code == codes.CATALOG_MISSING
