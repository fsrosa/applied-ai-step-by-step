"""`lab datasets fetch|verify|lock`, and the checksum-verifying fetcher runs use (spec §7.3)."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from lab.domain.datasets import (
    LockEntry,
    admission_errors,
    checksum_errors,
    source_key,
)
from lab.lesson_api import DatasetInfo
from lab.ports import DatasetLock, DatasetSourceBackend


class DatasetError(RuntimeError):
    pass


@dataclass
class DatasetReport:
    source: str
    files: dict[str, str] = field(default_factory=dict)  # file -> sha256
    locked: bool = False


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _key(info: DatasetInfo) -> str:
    return source_key(info.hf_repo, info.url)


async def _admit(info: DatasetInfo, backend: DatasetSourceBackend) -> None:
    errors = admission_errors(
        declared_license=info.license,
        revision=info.revision,
        override=info.license_override,
        meta=await backend.meta(info),
    )
    if errors:
        raise DatasetError(f"{info.name}: " + "; ".join(errors))


async def _download_all(
    info: DatasetInfo, backend: DatasetSourceBackend, *, offline: bool
) -> dict[str, str]:
    if not info.files:
        raise DatasetError(f"{info.name} declares no files")
    return {
        name: sha256_file(await backend.download(info, name, offline=offline))
        for name in info.files
    }


def _check_lock(info: DatasetInfo, lock: DatasetLock, actual: dict[str, str]) -> bool:
    entry = lock.read().get(_key(info))
    if entry is None:
        return False
    if entry.revision != info.revision:
        raise DatasetError(
            f"{info.name}: lock pins revision {entry.revision}, the lesson pins {info.revision}"
            " (run `lab datasets lock`)"
        )
    errors = checksum_errors(entry.files, actual)
    if errors:
        raise DatasetError(f"{info.name}: " + "; ".join(errors))
    return True


async def fetch(
    info: DatasetInfo, backend: DatasetSourceBackend, lock: DatasetLock
) -> DatasetReport:
    """Admit the source, download every file, verify against the lock when it has an entry."""
    await _admit(info, backend)
    files = await _download_all(info, backend, offline=False)
    return DatasetReport(_key(info), files, locked=_check_lock(info, lock, files))


async def verify(
    info: DatasetInfo, backend: DatasetSourceBackend, lock: DatasetLock
) -> DatasetReport:
    """Cached files only (no network): every file present and matching the lock."""
    files = await _download_all(info, backend, offline=True)
    if not _check_lock(info, lock, files):
        raise DatasetError(f"{info.name} is not in the lock; run `lab datasets lock`")
    return DatasetReport(_key(info), files, locked=True)


async def lock_dataset(
    info: DatasetInfo, backend: DatasetSourceBackend, lock: DatasetLock
) -> DatasetReport:
    """Admit, download and (re)write the lock entry for this source and revision."""
    await _admit(info, backend)
    files = await _download_all(info, backend, offline=False)
    entries = lock.read()
    entries[_key(info)] = LockEntry(
        name=info.name,
        source=_key(info),
        revision=info.revision,
        license=info.license,
        files=files,
    )
    lock.write(entries)
    return DatasetReport(_key(info), files, locked=True)


type DatasetAction = Literal["fetch", "verify", "lock"]


async def for_each_dataset(
    action: DatasetAction,
    infos: Sequence[DatasetInfo],
    backend: DatasetSourceBackend,
    lock: DatasetLock,
) -> AsyncIterator[DatasetReport]:
    """`lab datasets <action>` over a source's `info` and `extra_infos`: each is admitted,
    downloaded and locked or verified on its own; the first failure stops."""
    fn = {"fetch": fetch, "verify": verify, "lock": lock_dataset}[action]
    for info in infos:
        yield await fn(info, backend, lock)


class VerifiedFetcher:
    """The `DatasetFetcher` runs use: cached download plus a checksum check against the lock."""

    def __init__(self, backend: DatasetSourceBackend, lock: DatasetLock) -> None:
        self._backend = backend
        self._lock = lock

    async def file(self, info: DatasetInfo, filename: str) -> Path:
        entry = self._lock.read().get(_key(info))
        if entry is None or entry.revision != info.revision:
            raise DatasetError(
                f"{info.name} is not locked at {info.revision}; run `lab datasets lock`"
            )
        expected = entry.files.get(filename)
        if expected is None:
            raise DatasetError(f"{info.name}: {filename} is not in the lock")
        path = await self._backend.download(info, filename)
        actual = sha256_file(path)
        if actual != expected:
            raise DatasetError(f"{info.name}: {filename} sha256 does not match the lock")
        return path
