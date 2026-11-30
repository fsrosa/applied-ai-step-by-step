"""`lab/datasets.lock.toml` (committed)."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from pathlib import Path

from lab.domain.datasets import LockEntry, render_lock


class TomlDatasetLock:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> dict[str, LockEntry]:
        if not self.path.exists():
            return {}
        with self.path.open("rb") as f:
            data = tomllib.load(f)
        return {k: LockEntry.model_validate(v) for k, v in data.get("datasets", {}).items()}

    def write(self, entries: Mapping[str, LockEntry]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(render_lock(entries))
        tmp.replace(self.path)
