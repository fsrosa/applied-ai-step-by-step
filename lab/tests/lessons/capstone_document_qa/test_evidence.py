"""Evidence mapping: placeholders and FLOAT SELECTED captions."""

from __future__ import annotations

from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.evidence import coverage, evidence_chunks, maps_to, normalise


def test_evidence_maps_to_a_chunk_despite_inline_formula_placeholders() -> None:
    evidence = (
        "The loss is defined as INLINEFORM0 plus the regulariser BIBREF3 on the encoder outputs."
    )
    chunk = (
        "Method. The loss is defined as cross-entropy plus the regulariser on the encoder outputs."
        " See section 3 for details."
    )
    assert "inlineform" not in normalise(evidence)
    assert maps_to(evidence, chunk)


def test_float_selected_evidence_maps_by_caption() -> None:
    evidence = "FLOAT SELECTED: Table 2: Ablation on the development set."
    chunk = (
        "Results\nTable 2: Ablation on the development set.\n"
        "Removing attention drops F1 by 3 points."
    )
    assert maps_to(evidence, chunk)
    assert not maps_to(evidence, "Unrelated paragraph about beam search.")


def test_evidence_chunks_and_coverage() -> None:
    q = PaperQuestion(
        id="q1",
        stratum="answerable",
        paper_id="p1",
        question="What?",
        reference_answer="BERT",
        evidence=("We fine-tune BERT on the task.",),
    )
    chunks = {
        "c1": "Introduction. Transformers are useful.",
        "c2": "We fine-tune BERT on the task. Hyperparameters follow Devlin.",
    }
    mapped = evidence_chunks(q, chunks)
    assert mapped == frozenset({"c2"})
    assert coverage([q], {"q1": mapped}) == 1.0
    assert coverage([q], {"q1": frozenset()}) == 0.0
