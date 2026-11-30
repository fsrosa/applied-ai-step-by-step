"""Generation prompts and the strict JSON Schema for cited answers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from lab.lesson_api import Message
from lab.lessons.capstone_document_qa.guardrails import CITATION_IDS

PROMPT_VERSION = "1"

FREE_TEXT_SYSTEM = (
    "Answer the question about the paper using only the numbered excerpts."
    " Answer in at most 3 sentences."
)

CITED_SYSTEM = (
    "Answer using only the excerpts C1-C5. If they do not contain the answer, set"
    " `answerable` to false and leave `answer` empty. Cite the excerpts you used."
)

CITED_ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["answerable", "answer", "citations"],
    "properties": {
        "answerable": {"type": "boolean"},
        "answer": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {"type": "string", "enum": list(CITATION_IDS)},
        },
    },
}

CITED_ANSWER_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "cited_answer",
        "strict": True,
        "schema": CITED_ANSWER_SCHEMA,
    },
}


def free_text_messages(question: str, chunks: Sequence[str]) -> tuple[Message, ...]:
    excerpts = "\n\n".join(f"[{i}] {text}" for i, text in enumerate(chunks, start=1))
    return (
        Message(role="system", content=FREE_TEXT_SYSTEM),
        Message(role="user", content=f"Question: {question}\n\nExcerpts:\n{excerpts}"),
    )


def cited_messages(
    question: str,
    chunks: Sequence[tuple[str, str]],
    error: str | None = None,
) -> tuple[Message, ...]:
    """`chunks` are `(label, text)` with labels C1…C5."""
    excerpts = "\n\n".join(f"{label}: {text}" for label, text in chunks)
    user = f"Question: {question}\n\nExcerpts:\n{excerpts}"
    if error:
        user += f"\n\nYour previous answer failed validation: {error}\nPlease correct it."
    return (
        Message(role="system", content=CITED_SYSTEM),
        Message(role="user", content=user),
    )
