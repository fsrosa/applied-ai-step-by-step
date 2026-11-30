"""Per-variant tracing policy: deterministic sampling before a span is created (EXT-15)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class TracingPolicy:
    mode: Literal["on", "off"] = "on"
    sample_rate: float = 1.0  # 0 < rate <= 1 when mode is "on"

    def __post_init__(self) -> None:
        if self.mode == "on" and not 0.0 < self.sample_rate <= 1.0:
            raise ValueError(f"sample_rate must be in (0, 1], got {self.sample_rate}")

    @property
    def is_default(self) -> bool:
        return self.mode == "on" and self.sample_rate == 1.0

    def config(self) -> dict[str, float | str]:
        """Non-default fields for `RunConfig.tracing` (empty when default)."""
        if self.is_default:
            return {}
        out: dict[str, float | str] = {"mode": self.mode}
        if self.sample_rate != 1.0:
            out["sample_rate"] = self.sample_rate
        return out


DEFAULT_TRACING = TracingPolicy()


def deterministic_trace_id(seed: str) -> str:
    """32 lowercase hex chars: same rule as Langfuse SDK v5 `create_trace_id(seed=)`."""
    return hashlib.sha256(seed.encode("utf-8")).digest()[:16].hex()


def is_sampled(trace_id: str, sample_rate: float) -> bool:
    """OTel `TraceIdRatioBased` on the low 64 bits (Langfuse SDK v5 `sample_rate` too)."""
    if sample_rate >= 1.0:
        return True
    if sample_rate <= 0.0:
        return False
    return int(trace_id[16:], 16) < sample_rate * 2**64


def should_trace(policy: TracingPolicy, trace_seed: str) -> tuple[str | None, bool]:
    """Decide before opening a span. Returns `(trace_id_or_None, traced)`.

    `mode == "off"`: no id, not traced. Otherwise the deterministic id is always known (so
    unsampled samples can still look up orphan gateway generations); `traced` is whether a
    real span is opened.
    """
    if policy.mode == "off":
        return None, False
    trace_id = deterministic_trace_id(trace_seed)
    return trace_id, is_sampled(trace_id, policy.sample_rate)
