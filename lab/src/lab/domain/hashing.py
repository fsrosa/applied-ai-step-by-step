"""Stable hashes for run configurations and gateway requests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from typing import Any

from pydantic import BaseModel

from lab.domain.types import ChatRequest, RunConfig

# Fields added after the first runs were cached. Left out of the hash while they hold their
# default, so adding a field never invalidates caches or cassettes that do not use it.
ADDITIVE_CONFIG_FIELDS: tuple[str, ...] = (
    "alias_extras",
    "gateway",
    "strata",
    "tracing",
    "enrichment_version",
)
ADDITIVE_REQUEST_FIELDS: tuple[str, ...] = ("proxy",)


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


def _without_defaults(data: dict[str, Any], model: type[BaseModel], fields: Iterable[str]) -> None:
    for name in fields:
        info = model.model_fields[name]
        default = info.get_default(call_default_factory=True)
        if name in data and data[name] == _json(default):
            del data[name]


def _json(value: Any) -> Any:
    return json.loads(canonical(value))


def config_hash(config: RunConfig) -> str:
    data = config.model_dump(mode="json")
    _without_defaults(data, RunConfig, ADDITIVE_CONFIG_FIELDS)
    return sha256_hex(canonical(data))[:16]


def request_hash(request: ChatRequest) -> str:
    """Identifies a request for cassette lookup. The role, the provider session and the
    expectation flag are metadata, not part of the request; additive fields count only when
    set."""
    data = request.model_dump(mode="json", exclude={"role", "session", "expect"})
    _without_defaults(data, ChatRequest, ADDITIVE_REQUEST_FIELDS)
    return sha256_hex(canonical(data))[:24]
