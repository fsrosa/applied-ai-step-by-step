"""Unit tests for Qasper label / reference-answer derivers."""

from __future__ import annotations

from lab.lessons.capstone_document_qa.dataset import (
    AnnotatorAnswer,
    answer_type_of,
    label,
    parse_rows,
    reference_answer,
)


def _ans(
    *,
    unanswerable: bool = False,
    evidence: tuple[str, ...] = (),
    extractive: tuple[str, ...] = (),
    free_form: str = "",
    yes_no: bool | None = None,
) -> AnnotatorAnswer:
    return AnnotatorAnswer(
        unanswerable=unanswerable,
        evidence=evidence,
        extractive_spans=extractive,
        free_form_answer=free_form,
        yes_no=yes_no,
    )


def test_a_question_is_unanswerable_only_when_every_annotator_says_so() -> None:
    assert label([_ans(unanswerable=True), _ans(unanswerable=True)]) == "unanswerable"
    assert (
        label(
            [
                _ans(evidence=("p1",), free_form="yes"),
                _ans(evidence=("p1",), free_form="yes"),
            ]
        )
        == "answerable"
    )


def test_mixed_answerability_questions_are_excluded() -> None:
    assert label([_ans(unanswerable=True), _ans(evidence=("p",), free_form="x")]) is None
    assert label([_ans(free_form="x")]) is None  # answered but no evidence


def test_yes_no_reference_answers_become_sentences() -> None:
    assert reference_answer(_ans(yes_no=True, evidence=("e",))) == "Yes."
    assert reference_answer(_ans(yes_no=False, evidence=("e",))) == "No."
    assert (
        reference_answer(_ans(extractive=("span A", "span B"), evidence=("e",))) == "span A; span B"
    )
    assert reference_answer(_ans(free_form="  free text  ", evidence=("e",))) == "free text"
    assert answer_type_of(_ans(yes_no=True, evidence=("e",))) == "yes_no"


def test_parse_rows_keeps_only_unanimous_labels() -> None:
    rows = [
        {
            "id": "1909.00025",
            "title": "Example Paper",
            "qas": {
                "question": ["What method?", "Is it supervised?", "Mixed?"],
                "question_id": ["q1", "q2", "q3"],
                "answers": [
                    {
                        "answer": [
                            {
                                "unanswerable": False,
                                "extractive_spans": ["BERT"],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": ["We use BERT."],
                            },
                            {
                                "unanswerable": False,
                                "extractive_spans": ["BERT"],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": ["We use BERT."],
                            },
                        ]
                    },
                    {
                        "answer": [
                            {
                                "unanswerable": True,
                                "extractive_spans": [],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": [],
                            },
                            {
                                "unanswerable": True,
                                "extractive_spans": [],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": [],
                            },
                        ]
                    },
                    {
                        "answer": [
                            {
                                "unanswerable": True,
                                "extractive_spans": [],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": [],
                            },
                            {
                                "unanswerable": False,
                                "extractive_spans": ["x"],
                                "free_form_answer": "",
                                "yes_no": None,
                                "evidence": ["x"],
                            },
                        ]
                    },
                ],
            },
        }
    ]
    questions = parse_rows(rows)
    assert {q.id for q in questions} == {"q1", "q2"}
    by_id = {q.id: q for q in questions}
    assert by_id["q1"].stratum == "answerable"
    assert by_id["q1"].reference_answer == "BERT"
    assert by_id["q2"].stratum == "unanswerable"
    assert by_id["q2"].reference_answer is None
