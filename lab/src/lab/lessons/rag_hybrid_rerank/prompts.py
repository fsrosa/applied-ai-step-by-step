"""The generation prompt, shared by both answering variants so only retrieval changes."""

from __future__ import annotations

from collections.abc import Sequence

from lab.lesson_api import Message
from lab.lessons.rag_hybrid_rerank.dataset import Passage

PROMPT_VERSION = "1"

SYSTEM = (
    "Answer the biomedical question using only the numbered abstracts. Answer in at most 3"
    " sentences. If the abstracts do not contain the answer, say so."
)


def render_messages(question: str, passages: Sequence[Passage]) -> tuple[Message, ...]:
    abstracts = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(passages, start=1))
    return (
        Message(role="system", content=SYSTEM),
        Message(role="user", content=f"Question: {question}\n\nAbstracts:\n{abstracts}"),
    )
