"""Dataset admission rules and the `lab/datasets.lock.toml` format (spec §7.3)."""

from __future__ import annotations

import json
from collections.abc import Mapping

from lab.domain.types import Record


class SourceMeta(Record):
    """What the source says about itself (Hugging Face card metadata, or declared for HTTP)."""

    license: str | None
    gated: bool = False
    private: bool = False
    revision: str | None = None  # the revision the metadata was read at


class LockEntry(Record):
    name: str
    source: str  # Hugging Face repo id or URL
    revision: str
    license: str
    files: dict[str, str]  # file -> sha256


def source_key(hf_repo: str | None, url: str) -> str:
    return hf_repo or url


def admission_errors(
    *, declared_license: str, revision: str, override: str | None, meta: SourceMeta
) -> list[str]:
    """Public, ungated sources only; the declared SPDX license must match the source's."""
    errors: list[str] = []
    if meta.gated:
        errors.append("the source is gated; the lab only uses public, ungated datasets")
    if meta.private:
        errors.append("the source is private; the lab only uses public datasets")
    if meta.revision is not None and meta.revision != revision:
        errors.append(f"source revision {meta.revision} is not the pinned revision {revision}")
    if override is None:
        if meta.license is None:
            errors.append(
                "the source declares no license; set a reviewed license_override to use it"
            )
        elif meta.license.lower() != declared_license.lower():
            errors.append(
                f"declared license {declared_license} differs from the source's {meta.license}"
            )
    return errors


def checksum_errors(expected: Mapping[str, str], actual: Mapping[str, str]) -> list[str]:
    errors = [
        f"{name}: sha256 {actual[name][:12]}… does not match the lock ({sha[:12]}…)"
        for name, sha in sorted(expected.items())
        if name in actual and actual[name] != sha
    ]
    errors += [f"{name}: not in the lock" for name in sorted(set(actual) - set(expected))]
    return errors


def _q(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def render_lock(entries: Mapping[str, LockEntry]) -> str:
    lines = [
        "# Pinned dataset revisions and file checksums. Written by `lab datasets lock <lesson>`.",
        "",
    ]
    for key in sorted(entries):
        e = entries[key]
        lines += [
            f"[datasets.{_q(key)}]",
            f"name = {_q(e.name)}",
            f"source = {_q(e.source)}",
            f"revision = {_q(e.revision)}",
            f"license = {_q(e.license)}",
            "",
            f"[datasets.{_q(key)}.files]",
            *(f"{_q(f)} = {_q(e.files[f])}" for f in sorted(e.files)),
            "",
        ]
    return "\n".join(lines)
