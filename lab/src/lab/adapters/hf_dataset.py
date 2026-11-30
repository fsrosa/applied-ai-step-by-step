"""Dataset sources: the Hugging Face Hub (pinned revision), plain HTTPS files, a local directory."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from lab.domain.datasets import SourceMeta

if TYPE_CHECKING:
    from lab.lesson_api import DatasetInfo


class HuggingFaceFiles:
    """`hf_hub_download(..., repo_type="dataset", revision=<pinned sha>)` into the lab cache."""

    def __init__(self, cache_dir: Path, token: str | None = None) -> None:
        self._cache = cache_dir
        self._token = token or None

    async def meta(self, info: DatasetInfo) -> SourceMeta:
        from huggingface_hub import HfApi

        if info.hf_repo is None:
            raise ValueError(f"{info.name} has no hf_repo")
        ds = HfApi(token=self._token).dataset_info(info.hf_repo, revision=info.revision)
        license_: object = getattr(ds.card_data, "license", None)
        if isinstance(license_, list):
            license_ = license_[0] if len(license_) == 1 else ",".join(license_)
        return SourceMeta(
            license=str(license_) if license_ else None,
            gated=bool(ds.gated),
            private=bool(ds.private),
            revision=ds.sha,
        )

    async def download(self, info: DatasetInfo, filename: str, *, offline: bool = False) -> Path:
        from huggingface_hub import hf_hub_download

        if info.hf_repo is None:
            raise ValueError(f"{info.name} has no hf_repo")
        return Path(
            hf_hub_download(
                repo_id=info.hf_repo,
                filename=filename,
                repo_type="dataset",
                revision=info.revision,
                cache_dir=self._cache,
                token=self._token,
                local_files_only=offline,
            )
        )


class HttpFiles:
    """Non-Hub sources: one URL per file; the license is the lesson's declaration."""

    def __init__(self, cache_dir: Path) -> None:
        self._cache = cache_dir

    async def meta(self, info: DatasetInfo) -> SourceMeta:
        return SourceMeta(license=info.license, revision=info.revision)

    async def download(self, info: DatasetInfo, filename: str, *, offline: bool = False) -> Path:
        digest = hashlib.sha256(filename.encode()).hexdigest()[:16]
        target = self._cache / "http" / info.revision / digest / Path(filename).name
        if target.exists():
            return target
        if offline:
            raise FileNotFoundError(f"{filename} is not cached; run `lab datasets fetch`")
        target.parent.mkdir(parents=True, exist_ok=True)
        async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
            resp = await client.get(filename)
            resp.raise_for_status()
        tmp = target.with_suffix(".part")
        tmp.write_bytes(resp.content)
        tmp.replace(target)
        return target


class LocalFiles:
    """A directory with `meta.json` (SourceMeta) and the files: tests and vendored subsets."""

    def __init__(self, root: Path) -> None:
        self._root = root

    async def meta(self, info: DatasetInfo) -> SourceMeta:
        return SourceMeta.model_validate(json.loads((self._root / "meta.json").read_text()))

    async def download(self, info: DatasetInfo, filename: str, *, offline: bool = False) -> Path:
        path = self._root / filename
        if not path.exists():
            raise FileNotFoundError(f"{filename} not in {self._root}")
        return path


class DatasetSources:
    """Routes by source: the Hub when the lesson names an `hf_repo`, otherwise HTTPS."""

    def __init__(self, cache_dir: Path, hf_token: str | None = None) -> None:
        self._hf = HuggingFaceFiles(cache_dir / "hf", hf_token)
        self._http = HttpFiles(cache_dir)

    def _pick(self, info: DatasetInfo) -> HuggingFaceFiles | HttpFiles:
        return self._hf if info.hf_repo else self._http

    async def meta(self, info: DatasetInfo) -> SourceMeta:
        return await self._pick(info).meta(info)

    async def download(self, info: DatasetInfo, filename: str, *, offline: bool = False) -> Path:
        return await self._pick(info).download(info, filename, offline=offline)
