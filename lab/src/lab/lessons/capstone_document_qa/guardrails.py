"""Confidence gate, citation validator, and free-text refusal detector (pure)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

CITATION_IDS = ("C1", "C2", "C3", "C4", "C5")
CitationId = str  # narrowed at runtime to C1-C5

_REFUSAL = re.compile(
    r"(?:"
    r"not\s+(?:mentioned|stated|specified|provided|discussed)"
    r"|does\s+not\s+(?:say|mention|specify|provide|contain)"
    r"|no\s+information"
    r"|cannot\s+be\s+determined"
    r"|unanswerable"
    r"|not\s+enough\s+information"
    r")",
    re.IGNORECASE,
)
_CONTENT_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class CitedAnswer(BaseModel, frozen=True):
    answerable: bool
    answer: str = ""
    citations: list[str] = Field(default_factory=list)


def gate(rerank_scores: Sequence[float], tau: float) -> bool:
    """True = pass the gate (call the model); False = abstain without an LLM call."""
    if not rerank_scores:
        return False
    return max(rerank_scores) >= tau


def is_refusal(text: str) -> bool:
    return bool(_REFUSAL.search(text or ""))


def _tokens(text: str) -> set[str]:
    return set(_CONTENT_TOKEN.findall(text.lower()))


def validate_citations(
    answer: CitedAnswer,
    context_ids: Sequence[str],
    chunk_texts: Mapping[str, str],
) -> list[str]:
    """Return error messages; empty means the answer is valid.

    When `answerable` is false, citations are ignored. When true, every citation must be a
    known context id and share ≥ 1 content token with the answer text.
    """
    if not answer.answerable:
        return []
    allowed = set(context_ids)
    errors: list[str] = []
    if not answer.citations:
        errors.append("answerable answers must cite at least one excerpt")
        return errors
    answer_tokens = _tokens(answer.answer)
    for cid in answer.citations:
        if cid not in allowed:
            errors.append(f"unknown citation id {cid!r}; valid ids are {sorted(allowed)}")
            continue
        chunk = chunk_texts.get(cid, "")
        if not answer_tokens or not (_tokens(chunk) & answer_tokens):
            errors.append(
                f"citation {cid} shares no content tokens with the answer;"
                " cite a supporting excerpt"
            )
    return errors
