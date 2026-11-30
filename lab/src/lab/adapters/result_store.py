"""Run cache on disk: `runs/<lesson>/<variant>/<config_hash>/{manifest.json, samples.jsonl}`.
Append-only JSONL with fsync per batch; a torn last line (crash mid-write) is ignored."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from lab.domain.types import RunKey, RunManifest, SampleRecord, ScoreValue

type Scores = Mapping[str, ScoreValue]


class FsResultStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, key: RunKey) -> Path:
        return self.root / "runs" / key.lesson_id / key.variant_id / key.config_hash

    def _records(self, key: RunKey) -> list[SampleRecord]:
        path = self._dir(key) / "samples.jsonl"
        if not path.is_file():
            return []
        by_id: dict[str, SampleRecord] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = SampleRecord.model_validate_json(line)
            except ValidationError:
                continue  # torn write
            by_id[record.sample_id] = record
        return list(by_id.values())

    def cached_sample_ids(self, key: RunKey) -> set[str]:
        return {r.sample_id for r in self._records(key)}

    def append(self, key: RunKey, records: Sequence[SampleRecord]) -> None:
        if not records:
            return
        path = self._dir(key) / "samples.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        _heal_torn_line(path)
        with path.open("a", encoding="utf-8") as f:
            for r in records:
                f.write(r.model_dump_json() + "\n")
            f.flush()
            os.fsync(f.fileno())

    def load(self, key: RunKey) -> tuple[RunManifest, list[SampleRecord]] | None:
        path = self._dir(key) / "manifest.json"
        if not path.is_file():
            return None
        manifest = RunManifest.model_validate_json(path.read_text(encoding="utf-8"))
        return manifest, self._records(key)

    def write_manifest(self, key: RunKey, manifest: RunManifest) -> None:
        path = self._dir(key) / "manifest.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)

    def reset(self, key: RunKey) -> None:
        shutil.rmtree(self._dir(key), ignore_errors=True)

    def run_keys(self, lesson_id: str | None = None) -> list[RunKey]:
        base = self.root / "runs"
        lessons = [base / lesson_id] if lesson_id else sorted(base.glob("*"))
        keys: list[RunKey] = []
        for lesson_dir in lessons:
            for manifest in sorted(lesson_dir.glob("*/*/manifest.json")):
                h = manifest.parent
                keys.append(
                    RunKey(lesson_id=lesson_dir.name, variant_id=h.parent.name, config_hash=h.name)
                )
        return keys

    def artifacts_dir(self, lesson_id: str, name: str) -> Path:
        return self.root / "artifacts" / lesson_id / name

    def conversions_dir(self) -> Path:
        return self.root / "artifacts" / "conversions"

    def write_enrichment(self, key: RunKey, version: str, scores: Mapping[str, Scores]) -> None:
        path = self._dir(key) / "enrichment.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        existing = self.load_enrichment(key, version) or {}
        existing.update({sid: dict(s) for sid, s in scores.items()})
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for sample_id, sample_scores in sorted(existing.items()):
                f.write(
                    json.dumps(
                        {"version": version, "sample_id": sample_id, "scores": sample_scores},
                        sort_keys=True,
                    )
                    + "\n"
                )
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def load_enrichment(self, key: RunKey, version: str) -> dict[str, Scores] | None:
        path = self._dir(key) / "enrichment.jsonl"
        if not path.is_file():
            return None
        by_id: dict[str, Scores] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row: Any = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("version") != version:
                continue
            sample_id = row.get("sample_id")
            scores = row.get("scores")
            if isinstance(sample_id, str) and isinstance(scores, dict):
                by_id[sample_id] = scores
        return by_id or None


def _heal_torn_line(path: Path) -> None:
    """Terminate a partial last line so the next append starts on a fresh line."""
    if not path.is_file() or path.stat().st_size == 0:
        return
    with path.open("rb") as f:
        f.seek(-1, os.SEEK_END)
        last = f.read(1)
    if last != b"\n":
        with path.open("a", encoding="utf-8") as f:
            f.write("\n")
