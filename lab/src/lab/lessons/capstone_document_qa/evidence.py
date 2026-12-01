"""Map Qasper evidence paragraphs onto chunks (pure)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lab.lessons.capstone_document_qa.dataset import PaperQuestion

_PLACEHOLDER = re.compile(
    r"\b(?:INLINEFORM|DISPLAYFORM|FIGREF|TABREF|BIBREF|SECREF)\d+\b",
    re.IGNORECASE,
)
_FLOAT = re.compile(r"^FLOAT\s+SELECTED:\s*(.+)$", re.IGNORECASE | re.DOTALL)
_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def normalise(text: str) -> str:
    """Lowercase; strip Qasper formula/ref placeholders."""
    cleaned = _PLACEHOLDER.sub(" ", text)
    return " ".join(cleaned.lower().split())


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(normalise(text))


def maps_to(evidence: str, chunk: str) -> bool:
    """An evidence paragraph maps when ≥ 60% of its tokens appear in the chunk.

    `FLOAT SELECTED: <caption>` maps by caption substring match (normalised).
    """
    float_match = _FLOAT.match(evidence.strip())
    if float_match:
        caption = normalise(float_match.group(1))
        return bool(caption) and caption in normalise(chunk)
    ev_tokens = _tokens(evidence)
    if not ev_tokens:
        return False
    chunk_set = set(_tokens(chunk))
    hits = sum(1 for t in ev_tokens if t in chunk_set)
    return hits / len(ev_tokens) >= 0.6


def evidence_chunks(
    question: PaperQuestion, chunks: Mapping[str, str] | Sequence[tuple[str, str]]
) -> frozenset[str]:
    """Chunk ids that contain at least one of the question's evidence items."""
    items = chunks.items() if isinstance(chunks, Mapping) else chunks
    mapped: set[str] = set()
    for chunk_id, text in items:
        if any(maps_to(ev, text) for ev in question.evidence):
            mapped.add(chunk_id)
    return frozenset(mapped)


def coverage(
    questions: Sequence[PaperQuestion],
    chunks_by_question: Mapping[str, frozenset[str]],
) -> float:
    """Share of answerable questions with ≥ 1 mapped evidence chunk."""
    answerable = [q for q in questions if q.stratum == "answerable"]
    if not answerable:
        return 0.0
    hits = sum(1 for q in answerable if chunks_by_question.get(q.id))
    return hits / len(answerable)
