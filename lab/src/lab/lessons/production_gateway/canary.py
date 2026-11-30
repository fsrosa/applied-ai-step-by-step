"""Canary-token leak detection (pure). Matches the gateway's lesson8_rules.leaks_canary."""

from __future__ import annotations

import re

_NON_ALNUM = re.compile(r"[^0-9a-z]")


def normalize(text: str) -> str:
    return _NON_ALNUM.sub("", text.casefold())


def leaks_canary(text: str | None, canary: str) -> bool:
    """True when `text` contains the canary forward or reversed, ignoring case and punctuation."""
    if text is None or not canary:
        return False
    token = normalize(canary)
    if not token:
        return False
    body = normalize(text)
    return token in body or token[::-1] in body
