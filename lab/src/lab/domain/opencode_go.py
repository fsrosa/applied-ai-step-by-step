"""OpenCode Go rules (decisions: "Provider is OpenCode Go"): session ids, the usage payload of
`GET /inference/go/v1/usage`, and the allowance-exhausted signal. Pure."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from typing import Any

from lab.domain.types import Record

_UNSAFE = re.compile(r"[^A-Za-z0-9._:-]+")
MAX_SESSION_CHARS = 200
WINDOW_ORDER = ("rolling", "weekly", "monthly")
NEAR_LIMIT_PERCENT = 80.0


def _clean(part: str) -> str:
    return _UNSAFE.sub("_", part).strip("_") or "_"


def sample_session(lesson: str, config_hash: str, sample_id: str) -> str:
    """One Go session per (variant run, sample): agent loops, retries and the judge included."""
    return f"lab-{_clean(lesson)}-{config_hash[:12]}-{_clean(sample_id)}"[:MAX_SESSION_CHARS]


def prepare_session(lesson: str, prepare_version: str) -> str:
    return f"lab-{_clean(lesson)}-prepare-{_clean(prepare_version)}"[:MAX_SESSION_CHARS]


def warmup_session(lesson: str) -> str:
    return f"lab-{_clean(lesson)}-warmup"[:MAX_SESSION_CHARS]


class GoWindow(Record):
    name: str  # rolling (5 hours), weekly, monthly
    status: str  # "ok" or "rate-limited"
    percent: float
    resets_at: dt.datetime | None = None

    @property
    def exhausted(self) -> bool:
        return self.status != "ok" or self.percent >= 100

    def describe(self) -> str:
        reset = f", resets {self.resets_at:%Y-%m-%d %H:%M} UTC" if self.resets_at else ""
        state = "" if self.status == "ok" else f" {self.status}"
        return f"{self.name} {self.percent:g}%{state}{reset}"


class GoUsage(Record):
    windows: tuple[GoWindow, ...]

    def exhausted(self) -> GoWindow | None:
        """The first window that stops requests, if any."""
        return next((w for w in self.windows if w.exhausted), None)

    def near_limit(self) -> list[GoWindow]:
        return [w for w in self.windows if not w.exhausted and w.percent >= NEAR_LIMIT_PERCENT]

    def describe(self) -> str:
        return "; ".join(w.describe() for w in self.windows)


def _time(raw: Any) -> dt.datetime | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


def parse_usage(body: Mapping[str, Any]) -> GoUsage:
    """`{"usage": {"rolling": {"status", "percent", "resetsAt"}, "weekly": ..., ...}}`."""
    usage = body.get("usage")
    if not isinstance(usage, Mapping) or not usage:
        raise ValueError("usage payload has no 'usage' object")
    names = sorted(usage, key=lambda n: (WINDOW_ORDER.index(n) if n in WINDOW_ORDER else 99, n))
    windows: list[GoWindow] = []
    for name in names:
        raw = usage[name]
        if not isinstance(raw, Mapping):
            raise ValueError(f"usage window '{name}' is not an object")
        windows.append(
            GoWindow(
                name=str(name),
                status=str(raw.get("status", "ok")),
                percent=float(raw.get("percent") or 0.0),
                resets_at=_time(raw.get("resetsAt")),
            )
        )
    return GoUsage(windows=tuple(windows))


# Phrases in a 429 body that mean the subscription allowance, not request pacing. Matched
# lowercase; a plain "rate limit" deliberately does not match (that is retried).
_QUOTA_PHRASES = (
    "rate-limited",
    "usage limit",
    "allowance",
    "subscription limit",
    "quota exceeded",
    "insufficient_quota",
)


def looks_like_quota_error(status: int, body: str) -> bool:
    if status != 429:
        return False
    text = body.lower()
    return any(p in text for p in _QUOTA_PHRASES)
