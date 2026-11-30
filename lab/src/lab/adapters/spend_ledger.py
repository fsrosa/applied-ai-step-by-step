"""Committed, append-only spend ledger `lab/spend.jsonl` (spec §5.8)."""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from pydantic import ValidationError

from lab.domain.types import SpendEntry


class JsonlSpendLedger:
    def __init__(self, path: Path) -> None:
        self.path = path

    def append(self, entries: Sequence[SpendEntry]) -> None:
        if not entries:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            for e in entries:
                f.write(e.model_dump_json() + "\n")
            f.flush()
            os.fsync(f.fileno())

    def entries(self) -> list[SpendEntry]:
        if not self.path.is_file():
            return []
        out: list[SpendEntry] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                out.append(SpendEntry.model_validate_json(line))
            except ValidationError:
                continue
        return out


class ReadOnlyLedger:
    """Fake and replay modes: the real total still applies, nothing is written."""

    def __init__(self, inner: JsonlSpendLedger | None = None) -> None:
        self._inner = inner

    def append(self, entries: Sequence[SpendEntry]) -> None:
        return None

    def entries(self) -> list[SpendEntry]:
        return self._inner.entries() if self._inner else []


class MemoryLedger:
    def __init__(self, entries: Sequence[SpendEntry] = ()) -> None:
        self.items: list[SpendEntry] = list(entries)

    def append(self, entries: Sequence[SpendEntry]) -> None:
        self.items.extend(entries)

    def entries(self) -> list[SpendEntry]:
        return list(self.items)


class RunLockedError(RuntimeError):
    pass


@contextmanager
def run_lock(path: Path) -> Iterator[None]:
    """Exclusive lock so two runs cannot race on the ledger."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RunLockedError(f"another lab run holds {path}") from exc
        try:
            yield
        finally:
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
