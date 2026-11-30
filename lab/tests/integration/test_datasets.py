"""Dataset admission, locking and verification against a local fixture source."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from lab.adapters.dataset_lock import TomlDatasetLock
from lab.adapters.hf_dataset import LocalFiles
from lab.domain.datasets import SourceMeta, admission_errors, checksum_errors
from lab.lesson_api import DatasetInfo
from lab.orchestration.datasets import (
    DatasetError,
    VerifiedFetcher,
    fetch,
    lock_dataset,
    verify,
)

INFO = DatasetInfo(
    name="Fixture set",
    url="https://huggingface.co/datasets/org/fixture",
    license="Apache-2.0",
    revision="rev1",
    hf_repo="org/fixture",
    files=("a.jsonl", "sub/b.jsonl"),
)


def _source(tmp_path: Path, **meta: object) -> LocalFiles:
    root = tmp_path / "source"
    (root / "sub").mkdir(parents=True)
    (root / "a.jsonl").write_text('{"id": 1}\n')
    (root / "sub" / "b.jsonl").write_text('{"id": 2}\n')
    defaults: dict[str, object] = {"license": "apache-2.0", "revision": "rev1"}
    (root / "meta.json").write_text(json.dumps(defaults | meta))
    return LocalFiles(root)


def test_admission_rules() -> None:
    ok = SourceMeta(license="Apache-2.0", revision="r")
    assert (
        admission_errors(declared_license="apache-2.0", revision="r", override=None, meta=ok) == []
    )
    gated = SourceMeta(license="mit", gated=True, private=True, revision="x")
    errors = admission_errors(
        declared_license="Apache-2.0", revision="r", override=None, meta=gated
    )
    assert len(errors) == 4
    unlicensed = SourceMeta(license=None)
    assert (
        admission_errors(
            declared_license="CC-BY-4.0",
            revision="r",
            override="reviewed: README states CC-BY-4.0",
            meta=unlicensed,
        )
        == []
    )


def test_checksum_errors() -> None:
    assert checksum_errors({"a": "1" * 64}, {"a": "1" * 64}) == []
    errors = checksum_errors({"a": "1" * 64}, {"a": "2" * 64, "b": "3" * 64})
    assert [e.split(":")[0] for e in errors] == ["a", "b"]


async def test_lock_then_verify_and_fetch(tmp_path: Path) -> None:
    source = _source(tmp_path)
    lock = TomlDatasetLock(tmp_path / "datasets.lock.toml")
    report = await lock_dataset(INFO, source, lock)
    assert set(report.files) == {"a.jsonl", "sub/b.jsonl"}
    data = tomllib.loads(lock.path.read_text())
    assert data["datasets"]["org/fixture"]["revision"] == "rev1"
    assert (await verify(INFO, source, lock)).locked
    assert (await fetch(INFO, source, lock)).locked
    path = await VerifiedFetcher(source, lock).file(INFO, "a.jsonl")
    assert path.read_text() == '{"id": 1}\n'


async def test_tampered_file_fails_verification(tmp_path: Path) -> None:
    source = _source(tmp_path)
    lock = TomlDatasetLock(tmp_path / "datasets.lock.toml")
    await lock_dataset(INFO, source, lock)
    (tmp_path / "source" / "a.jsonl").write_text('{"id": 99}\n')
    with pytest.raises(DatasetError, match="does not match"):
        await verify(INFO, source, lock)
    with pytest.raises(DatasetError, match="does not match"):
        await VerifiedFetcher(source, lock).file(INFO, "a.jsonl")


async def test_gated_source_is_refused(tmp_path: Path) -> None:
    source = _source(tmp_path, gated=True)
    with pytest.raises(DatasetError, match="gated"):
        await lock_dataset(INFO, source, TomlDatasetLock(tmp_path / "l.toml"))


async def test_license_mismatch_is_an_error(tmp_path: Path) -> None:
    source = _source(tmp_path, license="cc-by-nc-4.0")
    with pytest.raises(DatasetError, match="differs"):
        await fetch(INFO, source, TomlDatasetLock(tmp_path / "l.toml"))


async def test_unlocked_dataset_cannot_be_loaded(tmp_path: Path) -> None:
    source = _source(tmp_path)
    with pytest.raises(DatasetError, match="not locked"):
        await VerifiedFetcher(source, TomlDatasetLock(tmp_path / "l.toml")).file(INFO, "a.jsonl")
