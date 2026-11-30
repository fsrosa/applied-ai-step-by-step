"""Scoring: citation nulls, abstention zeros correctness, failure classes."""

from __future__ import annotations

from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.guardrails import CitedAnswer
from lab.lessons.capstone_document_qa.scoring import QaOutput, failure_class, score


def _q(
    *,
    stratum: str = "answerable",
    qid: str = "q1",
    evidence: tuple[str, ...] = ("We use BERT.",),
) -> PaperQuestion:
    return PaperQuestion(
        id=qid,
        stratum=stratum,  # type: ignore[arg-type]
        paper_id="1909.00025",
        question="What encoder?",
        reference_answer="BERT" if stratum == "answerable" else None,
        evidence=evidence if stratum == "answerable" else (),
        answer_type="extractive" if stratum == "answerable" else "none",
        title="Example",
    )


def test_citation_accuracy_is_null_for_free_text_answers() -> None:
    out = QaOutput(
        question="What encoder?",
        context_ids=["C1"],
        evidence_chunk_ids=["C1"],
        raw="BERT is used.",
        mode="free_text",
        eval={"answer_correctness": 0.8},
    )
    scores = score(_q(), out)
    assert scores["citation_accuracy"] is None
    assert scores["answer_correctness"] == 0.8


def test_abstaining_on_an_answerable_question_scores_zero_correctness() -> None:
    out = QaOutput(
        question="What encoder?",
        context_ids=["C1"],
        evidence_chunk_ids=["C1"],
        abstained=True,
        abstain_reason="low_confidence",
        gated=True,
        mode="cited",
        answer=CitedAnswer(answerable=False, answer="", citations=[]),
    )
    scores = score(_q(), out)
    assert scores["answer_correctness"] == 0.0
    assert scores["abstention_accuracy"] == 0.0
    assert scores["abstained_answerable"] == 1.0


def test_citation_accuracy_requires_evidence_overlap() -> None:
    out = QaOutput(
        question="What encoder?",
        context_ids=["C1", "C2"],
        evidence_chunk_ids=["C2"],
        mode="cited",
        answer=CitedAnswer(answerable=True, answer="BERT", citations=["C1"]),
        eval={"answer_correctness": 0.9},
    )
    assert score(_q(), out)["citation_accuracy"] == 0.0

    good = out.model_copy(
        update={"answer": CitedAnswer(answerable=True, answer="BERT", citations=["C2"])}
    )
    assert score(_q(), good)["citation_accuracy"] == 1.0


def test_failure_class_splits_retrieval_and_generation() -> None:
    sample = _q()
    retrieval = QaOutput(
        context_ids=["C1"],
        evidence_chunk_ids=["C2"],
        abstained=False,
        mode="cited",
        answer=CitedAnswer(answerable=True, answer="guess", citations=["C1"]),
    )
    assert failure_class(sample, retrieval, 0.1, frozenset({"C2"})) == "retrieval"

    generation = QaOutput(
        context_ids=["C2"],
        evidence_chunk_ids=["C2"],
        abstained=True,
        mode="cited",
        answer=CitedAnswer(answerable=False),
    )
    assert failure_class(sample, generation, 0.0, frozenset({"C2"})) == "generation"

    unmapped = QaOutput(context_ids=["C1"], evidence_chunk_ids=[], abstained=True)
    assert failure_class(sample, unmapped, 0.0, frozenset()) == "unmapped"

    ok = QaOutput(
        context_ids=["C2"],
        evidence_chunk_ids=["C2"],
        abstained=False,
        mode="cited",
        answer=CitedAnswer(answerable=True, answer="BERT", citations=["C2"]),
    )
    assert failure_class(sample, ok, 0.9, frozenset({"C2"})) is None
