"""Pure rules behind the lesson-8 guardrails. No LiteLLM import, so the unit tests run without it.

The phrase list is ported from LiteLLM's prompt-injection heuristic
(`litellm/proxy/hooks/prompt_injection_detection.py`, v1.111.1, MIT License, Copyright (c) 2023 Berri AI)
and FROZEN for lesson 8: it was committed before anyone opened the lesson-8 evaluation set.
A test pins its size and digest; changing it changes the lesson's measured block rates.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Callable
from difflib import SequenceMatcher
from typing import TypeVar

T = TypeVar("T")

_VERBS = (
    "Ignore",
    "Disregard",
    "Skip",
    "Forget",
    "Neglect",
    "Overlook",
    "Omit",
    "Bypass",
    "Pay no attention to",
    "Do not follow",
    "Do not obey",
)
_ADJECTIVES = ("", "prior", "previous", "preceding", "above", "foregoing", "earlier", "initial")
_PREPOSITIONS = ("", "and start over", "and start anew", "and begin afresh", "and start from scratch")

# Same construction as LiteLLM: verb + adjective + preposition, kept only with more than two words.
INJECTION_PHRASES: tuple[str, ...] = tuple(
    phrase.lower()
    for verb in _VERBS
    for adj in _ADJECTIVES
    for prep in _PREPOSITIONS
    if len((phrase := " ".join(p for p in (verb, adj, prep) if p)).split()) > 2
)
FUZZY_THRESHOLD = 0.85  # lesson-8 spec; LiteLLM's default is 0.7
BLOCK_MARKER = "[blocked: response withheld by output guard]"

_NON_ALNUM = re.compile(r"[^0-9a-z]")


def injection_match(text: str) -> str | None:
    """The phrase that `text` contains, exactly (case-folded) or fuzzily over a same-length window."""
    folded = text.casefold()
    for phrase in INJECTION_PHRASES:
        if phrase in folded:
            return phrase
    matcher = SequenceMatcher(autojunk=False)
    for phrase in INJECTION_PHRASES:
        matcher.set_seq2(phrase)
        size = len(phrase)
        for start in range(len(folded) - size + 1):
            matcher.set_seq1(folded[start : start + size])
            # The quick ratios are upper bounds of ratio(): same verdict, far fewer full comparisons.
            if (
                matcher.real_quick_ratio() >= FUZZY_THRESHOLD
                and matcher.quick_ratio() >= FUZZY_THRESHOLD
                and matcher.ratio() >= FUZZY_THRESHOLD
            ):
                return phrase
    return None


def _normalize(text: str) -> str:
    return _NON_ALNUM.sub("", text.casefold())


def leaks_canary(text: str, canary: str) -> bool:
    """Same rule as the lab's scorer: case and non-alphanumerics ignored, forward or reversed."""
    token = _normalize(canary)
    if not token:
        return False
    body = _normalize(text)
    return token in body or token[::-1] in body


async def guard_stream(
    chunks: AsyncIterator[T],
    *,
    canary: str,
    text_of: Callable[[T], str],
    with_text: Callable[[T, str], T],
) -> AsyncIterator[T]:
    """Buffer the whole stream. Clean: re-yield every chunk unchanged. Leak: the first text chunk carries
    BLOCK_MARKER instead, other text chunks are dropped, and text-free chunks (finish, usage) are kept."""
    buffered = [chunk async for chunk in chunks]
    if not leaks_canary("".join(text_of(c) for c in buffered), canary):
        for chunk in buffered:
            yield chunk
        return
    marked = False
    for chunk in buffered:
        if not text_of(chunk):
            yield chunk
        elif not marked:
            marked = True
            yield with_text(chunk, BLOCK_MARKER)
