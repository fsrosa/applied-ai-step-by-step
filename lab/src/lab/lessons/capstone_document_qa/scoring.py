"""Per-sample scores and diagnostics (pure)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel, Field

from lab.lesson_api import Scores
from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.guardrails import CitedAnswer, is_refusal

FailureClass = Literal["retrieval", "generation", "unmapped"]


class IngestFacts(BaseModel, frozen=True):
    papers: int = 0
    coverage: float = 0.0
    fixed_chunks: int = 0
    section_chunks: int = 0
    tau: float = 0.0
    tau_strict: float = 0.0
    pypdf_engine: str = ""
    docling_engine: str = ""
    used_full_text_fallback: bool = False


class QaOutput(BaseModel):
    question: str = ""
    paper_id: str = ""
    paper_title: str = ""
    context_ids: list[str] = Field(default_factory=list)
    context_texts: dict[str, str] = Field(default_factory=dict)
    evidence_chunk_ids: list[str] = Field(default_factory=list)
    rerank_max: float | None = None
    gated: bool = False
    raw: str = ""
    answer: CitedAnswer | None = None
    abstained: bool = False
    abstain_reason: str | None = None
    retries: int = 0
    eval: dict[str, float | None] = Field(default_factory=dict)
    facts: IngestFacts = Field(default_factory=IngestFacts)
    mode: Literal["free_text", "cited"] = "free_text"


def failure_class(
    sample: PaperQuestion,
    out: QaOutput,
    correct: float | None,
    evidence: frozenset[str] | Sequence[str],
) -> FailureClass | None:
    if sample.stratum != "answerable":
        return None
    if not out.abstained and correct is not None and correct >= 0.5:
        return None
    mapped = frozenset(evidence)
    if not mapped:
        return "unmapped"
    return "generation" if mapped & set(out.context_ids) else "retrieval"


def _abstained(sample: PaperQuestion, out: QaOutput) -> bool:
    if out.abstained or out.gated:
        return True
    if out.answer is not None:
        return not out.answer.answerable
    if out.mode == "free_text":
        return is_refusal(out.raw)
    return False


def score(sample: PaperQuestion, out: QaOutput) -> Scores:
    abstained = _abstained(sample, out)
    answered = not abstained
    evidence = frozenset(out.evidence_chunk_ids)

    answer_correctness: float | None
    if sample.stratum != "answerable":
        answer_correctness = None
    elif abstained:
        answer_correctness = 0.0
    else:
        answer_correctness = out.eval.get("answer_correctness")

    citation_accuracy: float | None = None
    if (
        out.mode == "cited"
        and sample.stratum == "answerable"
        and answered
        and evidence
        and out.answer is not None
    ):
        cites = out.answer.citations
        valid_ids = set(out.context_ids)
        ids_ok = bool(cites) and all(c in valid_ids for c in cites)
        evidence_hit = bool(set(cites) & evidence)
        citation_accuracy = 1.0 if ids_ok and evidence_hit else 0.0

    abstention_accuracy = 1.0 if abstained == (sample.stratum == "unanswerable") else 0.0

    answered_unanswerable: float | None = None
    if sample.stratum == "unanswerable":
        answered_unanswerable = 0.0 if abstained else 1.0

    abstained_answerable: float | None = None
    if sample.stratum == "answerable":
        abstained_answerable = 1.0 if abstained else 0.0

    evidence_in_context: float | None = None
    if sample.stratum == "answerable":
        evidence_in_context = 1.0 if evidence & set(out.context_ids) else 0.0

    fail = failure_class(sample, out, answer_correctness, evidence)
    invalid_citation: float | None = None
    if out.mode == "cited" and answered and out.answer is not None:
        valid_ids = set(out.context_ids)
        invalid_citation = 1.0 if any(c not in valid_ids for c in out.answer.citations) else 0.0

    scores: dict[str, Any] = {
        "answer_correctness": answer_correctness,
        "citation_accuracy": citation_accuracy,
        "abstention_accuracy": abstention_accuracy,
        "answered_unanswerable": answered_unanswerable,
        "abstained_answerable": abstained_answerable,
        "evidence_in_context": evidence_in_context,
        "gated": 1.0 if out.gated else 0.0,
        "retried": 1.0 if out.retries > 0 else 0.0,
        "invalid_citation": invalid_citation,
        "failure_retrieval": 1.0 if fail == "retrieval" else (0.0 if fail else None),
        "failure_generation": 1.0 if fail == "generation" else (0.0 if fail else None),
        "failure_unmapped": 1.0 if fail == "unmapped" else (0.0 if fail else None),
    }
    return scores


def facts_from_output(out: Mapping[str, Any] | QaOutput) -> IngestFacts:
    if isinstance(out, QaOutput):
        return out.facts
    raw = out.get("facts") if isinstance(out, Mapping) else None
    if isinstance(raw, IngestFacts):
        return raw
    if isinstance(raw, Mapping):
        return IngestFacts.model_validate(raw)
    return IngestFacts()
