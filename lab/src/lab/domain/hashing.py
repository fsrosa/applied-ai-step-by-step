"""Stable hashes for run configurations and gateway requests."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel

from lab.domain.types import ChatRequest, RunConfig


def _plain(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    raise TypeError(f"not canonicalisable: {type(obj).__name__}")


def canonical(obj: Any) -> bytes:
    """Sorted-keys, compact JSON. Pydantic models are dumped in JSON mode."""
    data = obj.model_dump(mode="json") if isinstance(obj, BaseModel) else obj
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_plain
    ).encode()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def config_hash(config: RunConfig) -> str:
    return sha256_hex(canonical(config))[:16]


def request_hash(request: ChatRequest) -> str:
    """Identifies a request for cassette lookup. The role is metadata, not part of the request."""
    return sha256_hex(canonical(request.model_dump(mode="json", exclude={"role"})))[:24]
