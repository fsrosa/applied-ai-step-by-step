"""`lesson-contract fmt`: rewrites valid, non-canonical lesson and catalog files."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from lesson_contract import fs
from lesson_contract.issues import Issue
from lesson_contract.models import Catalog, Lesson
from lesson_contract.parsing import parse_document
from lesson_contract.rules import CATALOG_FILE, canonical_json


@dataclass
class FmtResult:
    rewritten: list[Path] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)


def run_fmt(lessons_dir: Path, today: dt.date) -> FmtResult:
    result = FmtResult()
    for path in fs.list_json_files(lessons_dir):
        text = fs.read_text(path)
        model_type: type[BaseModel] = Catalog if path.name == CATALOG_FILE else Lesson
        model, problems = parse_document(model_type, text, today)
        if model is None:
            result.issues += [issue.in_file(path.name) for issue in problems]
            continue
        canonical = canonical_json(model)
        if text != canonical:
            fs.write_text(path, canonical)
            result.rewritten.append(path)
    return result
