"""Lesson `capstone-document-qa`: PDF → hybrid retrieval → cited answers → guardrails."""

from __future__ import annotations

import json
import re

from lab.lesson_api import ChatRequest, FakeReply, LessonModule
from lab.lessons.capstone_document_qa.dataset import SOURCE, PaperQuestion
from lab.lessons.capstone_document_qa.documents import documents
from lab.lessons.capstone_document_qa.metrics import METRICS
from lab.lessons.capstone_document_qa.narrative import CLAIMS, LESSON_ID, NOTES, build_lesson
from lab.lessons.capstone_document_qa.prepare import CapstoneResources, prepare, prepare_estimate
from lab.lessons.capstone_document_qa.scoring import QaOutput, score
from lab.lessons.capstone_document_qa.variants import VARIANTS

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
_CLAUSE = re.compile(r"(?<=[.!?])\s+|[,;:]\s+|\s+(?:and|but|while|which)\s+")
MIN_OVERLAP = 2


def _words(text: str) -> set[str]:
    return {w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 2}


def _excerpts(text: str) -> list[tuple[str, str]]:
    body = text.split("Excerpts:\n", 1)[-1].split("\n\nYour previous answer", 1)[0]
    marks = list(_EXCERPT.finditer(body))
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        out.append((m.group(1) or m.group(2), body[m.end() : end].strip()))
    return out


def _best_sentence(question: str, text: str) -> tuple[str, str, int]:
    """The excerpt sentence sharing the most content words with the question."""
    asked = _words(question)
    best = ("", "", 0)
    for label, excerpt in _excerpts(text):
        for sentence in _SENTENCE.split(excerpt):
            overlap = len(asked & _words(sentence))
            if overlap > best[2]:
                best = (label, " ".join(sentence.split())[:400], overlap)
    return best


def _judge(prompt: str) -> str:
    """Ragas FactualCorrectness, by word overlap: clauses are claims; a statement is
    supported when most of its content words appear in the context."""
    raw = prompt.rsplit("input: ", 1)[-1].rsplit("\nOutput:", 1)[0]
    try:
        data = json.loads(raw)
    except ValueError:
        return json.dumps({"claims": [], "statements": []})
    if "response" in data:
        clauses = _CLAUSE.split(str(data["response"]))
        claims = [c.strip() for c in clauses if len(_words(c)) >= MIN_OVERLAP]
        return json.dumps({"claims": claims})
    context = _words(str(data.get("context", "")))
    verdicts = []
    for statement in data.get("statements") or []:
        words = _words(str(statement))
        supported = bool(words) and len(words & context) / len(words) >= 0.5
        verdicts.append(
            {"statement": statement, "reason": "word overlap", "verdict": int(supported)}
        )
    return json.dumps({"statements": verdicts})


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """`--fake`: answers quote the excerpt sentence closest to the question (abstaining when
    nothing overlaps), and the judge scores by word overlap, so retrieval quality shows."""
    text = " ".join(m.content or "" for m in req.messages)
    if req.role == "judge":
        return _judge(text)
    match = re.search(r"Question:\s*(.+?)(?:\n\nExcerpts:|$)", text, re.S)
    question = match.group(1).strip() if match else ""
    label, sentence, overlap = _best_sentence(question, text)
    fmt = req.response_format
    if isinstance(fmt, dict) and fmt.get("type") == "json_schema":
        if overlap < MIN_OVERLAP:
            return json.dumps({"answerable": False, "answer": "", "citations": []})
        return json.dumps({"answerable": True, "answer": sentence, "citations": [label]})
    if overlap < MIN_OVERLAP:
        return "The excerpts do not answer this question."
    return sentence


LESSON: LessonModule[PaperQuestion, QaOutput, CapstoneResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator", "embedder", "reranker", "judge"}),
    dataset=SOURCE,
    default_sample=80,
    sample_seed=20261130,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    prepare_version="1",
    prepare_estimate=prepare_estimate,
    notes=NOTES,
    fake_responder=fake_responder,
    documents=documents,
)
