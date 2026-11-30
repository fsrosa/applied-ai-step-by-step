"""Token counting for pre-run estimates only (measured tokens always come from provider usage)."""

from __future__ import annotations

import math
from typing import Any


class CharCounter:
    """~4 characters per token; used offline and when tiktoken's encoding is unavailable."""

    def count(self, text: str) -> int:
        return math.ceil(len(text) / 4)


class TiktokenCounter:
    """`o200k_base`. tiktoken downloads the encoding on first use; offline it falls back to
    `CharCounter`."""

    def __init__(self, encoding: str = "o200k_base") -> None:
        self._name = encoding
        self._enc: Any = None
        self._fallback = CharCounter()
        self._failed = False

    def count(self, text: str) -> int:
        if self._enc is None and not self._failed:
            try:
                import tiktoken

                self._enc = tiktoken.get_encoding(self._name)
            except Exception:
                self._failed = True
        if self._enc is None:
            return self._fallback.count(text)
        return len(self._enc.encode(text, disallowed_special=()))
