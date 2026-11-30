"""Gate, citation validator, and refusal detector."""

from __future__ import annotations

from lab.lessons.capstone_document_qa.guardrails import (
    CitedAnswer,
    gate,
    is_refusal,
    validate_citations,
)


def test_gate_abstains_below_threshold_without_calling_the_model() -> None:
    assert gate([0.1, 0.2, 0.3], tau=0.5) is False
    assert gate([0.1, 0.6, 0.2], tau=0.5) is True
    assert gate([], tau=0.5) is False


def test_validator_rejects_unknown_citation_ids() -> None:
    answer = CitedAnswer(answerable=True, answer="BERT is used.", citations=["C7"])
    errors = validate_citations(
        answer,
        context_ids=["C1", "C2", "C3", "C4", "C5"],
        chunk_texts={"C1": "We use BERT.", "C2": "x", "C3": "y", "C4": "z", "C5": "w"},
    )
    assert errors
    assert any("C7" in e for e in errors)


def test_validator_rejects_a_citation_that_shares_no_content_with_the_answer() -> None:
    answer = CitedAnswer(
        answerable=True,
        answer="The model uses beam search decoding.",
        citations=["C1"],
    )
    errors = validate_citations(
        answer,
        context_ids=["C1", "C2"],
        chunk_texts={"C1": "We fine-tune BERT on GLUE.", "C2": "Beam search decoding helps."},
    )
    assert errors
    assert any("shares no content" in e for e in errors)

    ok = CitedAnswer(
        answerable=True,
        answer="The model uses beam search decoding.",
        citations=["C2"],
    )
    assert (
        validate_citations(
            ok,
            context_ids=["C1", "C2"],
            chunk_texts={"C1": "We fine-tune BERT on GLUE.", "C2": "Beam search decoding helps."},
        )
        == []
    )


def test_refusal_detector_on_recorded_outputs() -> None:
    refusals = [
        "The paper does not mention the training hardware.",
        "This information is not provided in the excerpts.",
        "There is no information about the dataset size.",
        "The answer cannot be determined from the given excerpts.",
        "Unanswerable based on the context.",
        "Not enough information is available.",
    ]
    answers = [
        "The authors use a Transformer encoder with 6 layers.",
        "Yes, the model is trained end-to-end on the labelled data.",
        "BERT is fine-tuned for three epochs.",
    ]
    for text in refusals:
        assert is_refusal(text), text
    for text in answers:
        assert not is_refusal(text), text
