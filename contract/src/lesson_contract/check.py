"""`lesson-contract check`: lessons, catalog, cross-file rules and schema freshness."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from lesson_contract import fs
from lesson_contract import issues as codes
from lesson_contract.issues import Issue
from lesson_contract.models import Catalog, Lesson
from lesson_contract.parsing import parse_document
from lesson_contract.rules import CATALOG_FILE, lesson_issues, repository_issues
from lesson_contract.schema_gen import build_schemas


def run_check(lessons_dir: Path, schema_dir: Path | None, today: dt.date) -> list[Issue]:
    """Full check. `schema_dir=None` skips schema freshness (G1), e.g. for the lab's export."""
    found = schema_freshness_issues(schema_dir) if schema_dir is not None else []
    found += validate_repository(lessons_dir, today)
    return found


def validate_repository(lessons_dir: Path, today: dt.date | None = None) -> list[Issue]:
    """Lesson, catalog and cross-file rules for every file in `lessons_dir`; no generated files.

    Returns errors and warnings; filter with `Issue.is_error`.
    """
    today = today or dt.date.today()
    found: list[Issue] = []
    files = {path.name: fs.read_text(path) for path in fs.list_json_files(lessons_dir)}
    lessons: dict[str, Lesson] = {}
    errors: dict[str, list[Issue]] = {}
    for name, text in files.items():
        if name == CATALOG_FILE:
            continue
        lesson, problems = parse_document(Lesson, text, today)
        if lesson is not None:
            lessons[name] = lesson
            found += [w.in_file(name) for w in codes.warnings(lesson_issues(lesson, today))]
        else:
            errors[name] = problems
            found += [issue.in_file(name) for issue in problems]

    if CATALOG_FILE not in files:
        found.append(
            Issue(
                codes.CATALOG_MISSING, "", f"{lessons_dir / CATALOG_FILE} does not exist"
            ).in_file(CATALOG_FILE)
        )
        return found
    catalog, problems = parse_document(Catalog, files[CATALOG_FILE], today)
    if catalog is None:
        found += [issue.in_file(CATALOG_FILE) for issue in problems]
        return found
    found += repository_issues(catalog, lessons, errors, files)
    return found


def schema_freshness_issues(schema_dir: Path) -> list[Issue]:
    found: list[Issue] = []
    for name, expected in build_schemas().items():
        if fs.read_text_if_exists(schema_dir / name) != expected:
            found.append(
                Issue(
                    codes.SCHEMA_STALE,
                    "",
                    "schema differs from the current models; run `make contract-gen`",
                ).in_file(str(schema_dir / name))
            )
    return found
