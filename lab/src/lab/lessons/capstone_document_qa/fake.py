"""Offline reader and judge for `lab run --fake`.

The dataset loader registers each answerable question's reference answer and Qasper evidence
paragraphs. The scripted reader decides to answer when an excerpt sentence shares at least
`MIN_OVERLAP` content words with the question. It gets the answer right only when a gold
paragraph is among its excerpts, and less often the lower that paragraph ranks
(lost-in-the-middle) or the longer the excerpt around it, so answer correctness follows
retrieval quality; otherwise it quotes the closest sentence, which the judge scores by word
overlap.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Sequence

from lab.lesson_api import ChatRequest, FakeReply
from lab.lessons.capstone_document_qa.evidence import maps_to

# Chance the reader extracts the answer when the first gold excerpt sits at rank 1…5,
# scaled down for excerpts longer than FOCUS_CHARS (the answer is buried in more text).
READ_BY_RANK = (0.95, 0.85, 0.75, 0.65, 0.55)
FOCUS_CHARS = 1800
MIN_OVERLAP = 2
SUPPORT = 0.5
STEM = 5

_GOLD: dict[str, tuple[str, tuple[str, ...]]] = {}

_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    [
        "the",
        "a",
        "an",
        "of",
        "to",
        "in",
        "and",
        "or",
        "for",
        "on",
        "with",
        "by",
        "is",
        "are",
        "was",
        "were",
        "be",
        "this",
        "that",
        "these",
        "those",
        "what",
        "which",
        "how",
        "does",
        "do",
        "did",
        "their",
        "its",
        "it",
        "as",
        "from",
        "at",
        "they",
        "we",
        "our",
        "paper",
        "use",
        "used",
        "using",
    ]
)
_EXCERPT = re.compile(r"(?:^|\n\n)(?:\[(\d)\] |(C\d): )", re.M)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def remember(items: Iterable[tuple[str, str, Sequence[str]]]) -> None:
    """`(question, reference_answer, evidence paragraphs)` for answerable questions."""
    for question, reference, evidence in items:
        _GOLD[question.strip()] = (reference, tuple(evidence))


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def _stems(text: str) -> set[str]:
    return {w[:STEM] for w in _words(text)}


def _excerpts(text: str) -> list[tuple[str, str]]:
    body = text.split("Excerpts:\n", 1)[-1].split("\n\nYour previous answer", 1)[0]
    marks = list(_EXCERPT.finditer(body))
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        out.append((m.group(1) or m.group(2), body[m.end() : end].strip()))
    return out


def _fraction(text: str) -> float:
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big") / 2**64


def _best_sentence(question: str, excerpts: Sequence[tuple[str, str]]) -> tuple[str, str, int]:
    """The excerpt sentence sharing the most content words with the question."""
    asked = _words(question)
    best = ("", "", 0)
    for label, excerpt in excerpts:
        for sentence in _SENTENCE.split(excerpt):
            overlap = len(asked & _words(sentence))
            if overlap > best[2]:
                best = (label, " ".join(sentence.split())[:400], overlap)
    return best


def _read(question: str, excerpts: Sequence[tuple[str, str]]) -> tuple[str, str] | None:
    """`(label, answer)` when the reader finds the gold paragraph and extracts the answer."""
    gold = _GOLD.get(question)
    if gold is None:
        return None
    reference, evidence = gold
    for rank, (label, excerpt) in enumerate(excerpts[: len(READ_BY_RANK)]):
        if any(maps_to(e, excerpt) for e in evidence):
            focus = min(1.0, FOCUS_CHARS / max(len(excerpt), 1)) ** 2
            hit = _fraction(question) < READ_BY_RANK[rank] * focus
            return (label, reference) if hit else None
    return None


def _judge(prompt: str) -> str:
    """Ragas FactualCorrectness, by word overlap: each text is one claim, supported when the
    shorter of claim and context is at least half covered by the other's word stems."""
    raw = prompt.rsplit("input: ", 1)[-1].rsplit("\nOutput:", 1)[0]
    try:
        data = json.loads(raw)
    except ValueError:
        return json.dumps({"claims": [], "statements": []})
    if "response" in data:
        text = " ".join(str(data["response"]).split())
        return json.dumps({"claims": [text] if _words(text) else []})
    context = _stems(str(data.get("context", "")))
    verdicts = []
    for statement in data.get("statements") or []:
        words = _stems(str(statement))
        shorter = min(len(words), len(context))
        supported = shorter > 0 and len(words & context) / shorter >= SUPPORT
        verdicts.append(
            {"statement": statement, "reason": "word overlap", "verdict": int(supported)}
        )
    return json.dumps({"statements": verdicts})


def fake_responder(req: ChatRequest) -> FakeReply | str:
    text = " ".join(m.content or "" for m in req.messages)
    if req.role == "judge":
        return _judge(text)
    match = re.search(r"Question:\s*(.+?)(?:\n\nExcerpts:|$)", text, re.S)
    question = match.group(1).strip() if match else ""
    excerpts = _excerpts(text)
    label, answer, overlap = _best_sentence(question, excerpts)
    read = _read(question, excerpts)
    if read is not None:
        label, answer = read
    fmt = req.response_format
    if isinstance(fmt, dict) and fmt.get("type") == "json_schema":
        if overlap < MIN_OVERLAP:
            return json.dumps({"answerable": False, "answer": "", "citations": []})
        return json.dumps({"answerable": True, "answer": answer, "citations": [label]})
    if overlap < MIN_OVERLAP:
        return "The excerpts do not answer this question."
    return answer
