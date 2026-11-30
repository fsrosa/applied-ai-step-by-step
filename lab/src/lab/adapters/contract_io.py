"""Reads and writes `lessons/` through the contract package (canonical form, in-process
validation without schema freshness)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from lesson_contract import Catalog, Issue, Lesson, canonical_json, validate_repository

CATALOG = "catalog.json"


class FsContractIO:
    def __init__(self, lessons_dir: Path) -> None:
        self._dir = lessons_dir

    @property
    def lessons_dir(self) -> Path:
        return self._dir

    def read_bytes(self, name: str) -> bytes | None:
        path = self._dir / name
        return path.read_bytes() if path.is_file() else None

    def write_bytes(self, name: str, data: bytes | None) -> None:
        path = self._dir / name
        if data is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def write_lesson(self, lesson: Lesson) -> str:
        name = f"{lesson.id}.json"
        self.write_bytes(name, canonical_json(lesson).encode())
        return name

    def read_lesson(self, lesson_id: str) -> Lesson | None:
        data = self.read_bytes(f"{lesson_id}.json")
        if data is None:
            return None
        return Lesson.model_validate_json(data, context={"today": dt.date.max})

    def read_catalog(self) -> Catalog:
        data = self.read_bytes(CATALOG)
        if data is None:
            raise FileNotFoundError(self._dir / CATALOG)
        return Catalog.model_validate_json(data)

    def write_catalog(self, catalog: Catalog) -> None:
        self.write_bytes(CATALOG, canonical_json(catalog).encode())

    def validate(self, today: dt.date) -> list[Issue]:
        return validate_repository(self._dir, today)
