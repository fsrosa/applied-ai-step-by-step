"""Qasper (test + validation): unanimous-answerability questions about NLP papers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from lab.lesson_api import DatasetInfo
from lab.ports import DatasetFetcher

TEST_FILE = "qasper/test/0000.parquet"
VALIDATION_FILE = "qasper/validation/0000.parquet"
REVISION = "06806e4608976fc2fac0a090ac425d5b2b29caf4"

INFO = DatasetInfo(
    name="Qasper (test split, unanimous-answerability subset)",
    url="https://huggingface.co/datasets/allenai/qasper",
    license="CC-BY-4.0",
    revision=REVISION,
    subset=("80 questions (40 answerable, 40 unanswerable) about 62 NLP papers; arXiv v1 PDFs"),
    redistributable=True,
    hf_repo="allenai/qasper",
    files=(TEST_FILE, VALIDATION_FILE),
    license_override="CC-BY-4.0 per the AllenAI Qasper release page; the HF card declares none",
)

ARXIV_INFO = DatasetInfo(
    name="arXiv PDFs of the Qasper papers",
    url="https://arxiv.org/",
    license="arXiv per-paper licences",
    revision="v1",
    subset="arXiv v1 PDFs for the 62 candidate papers (and calibration papers)",
    redistributable=False,
    files=(),
    min_interval_s=3.0,
    user_agent="applied-ai-lab/1 (+https://github.com/fsrosa/applied-ai-step-by-step)",
)

Stratum = Literal["answerable", "unanswerable"]
AnswerType = Literal["extractive", "free_form", "yes_no", "none"]


class PaperQuestion(BaseModel, frozen=True):
    id: str
    stratum: Stratum
    paper_id: str
    question: str
    reference_answer: str | None
    evidence: tuple[str, ...] = ()
    answer_type: AnswerType = "none"
    title: str = ""


class Paper(BaseModel, frozen=True):
    paper_id: str
    title: str
    pdf_sha256: str = ""


class AnnotatorAnswer(BaseModel, frozen=True):
    unanswerable: bool
    extractive_spans: tuple[str, ...] = ()
    free_form_answer: str = ""
    yes_no: bool | None = None
    evidence: tuple[str, ...] = ()


def label(answers: Sequence[AnnotatorAnswer]) -> Stratum | None:
    """Unanimous answerability only; mixed labels are excluded."""
    if not answers:
        return None
    if all(a.unanswerable for a in answers):
        return "unanswerable"
    if all(not a.unanswerable and a.evidence for a in answers):
        return "answerable"
    return None


def reference_answer(answer: AnnotatorAnswer) -> str:
    if answer.yes_no is True:
        return "Yes."
    if answer.yes_no is False:
        return "No."
    if answer.extractive_spans:
        return "; ".join(s.strip() for s in answer.extractive_spans if s.strip())
    return answer.free_form_answer.strip()


def answer_type_of(answer: AnnotatorAnswer) -> AnswerType:
    if answer.unanswerable:
        return "none"
    if answer.yes_no is not None:
        return "yes_no"
    if answer.extractive_spans:
        return "extractive"
    if answer.free_form_answer.strip():
        return "free_form"
    return "none"


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list | tuple):
        return list(value)
    return [value]


def _parse_annotator(raw: Mapping[str, Any]) -> AnnotatorAnswer:
    yes_no = raw.get("yes_no")
    if isinstance(yes_no, str):
        lowered = yes_no.strip().lower()
        yes_no = True if lowered == "yes" else False if lowered == "no" else None
    return AnnotatorAnswer(
        unanswerable=bool(raw.get("unanswerable", False)),
        extractive_spans=tuple(
            str(s) for s in _as_list(raw.get("extractive_spans")) if str(s).strip()
        ),
        free_form_answer=str(raw.get("free_form_answer") or ""),
        yes_no=yes_no if isinstance(yes_no, bool) else None,
        evidence=tuple(str(e) for e in _as_list(raw.get("evidence")) if str(e).strip()),
    )


def _qas_entries(row: Mapping[str, Any]) -> list[dict[str, Any]]:
    qas = row.get("qas")
    if isinstance(qas, list):
        return [q for q in qas if isinstance(q, dict)]
    if not isinstance(qas, Mapping):
        return []
    questions = _as_list(qas.get("question"))
    ids = _as_list(qas.get("question_id"))
    answers_wrap = _as_list(qas.get("answers"))
    out: list[dict[str, Any]] = []
    for i, question in enumerate(questions):
        wrap = answers_wrap[i] if i < len(answers_wrap) else {}
        annotators = wrap.get("answer") if isinstance(wrap, Mapping) else wrap
        out.append(
            {
                "question": question,
                "question_id": ids[i] if i < len(ids) else f"{row.get('id', 'p')}_q{i}",
                "answers": _as_list(annotators),
            }
        )
    return out


def parse_rows(rows: Iterable[Mapping[str, Any]]) -> list[PaperQuestion]:
    """Flatten Qasper paper rows into unanimous-label questions."""
    questions: list[PaperQuestion] = []
    for row in rows:
        paper_id = str(row.get("id") or row.get("paper_id") or "").strip()
        title = str(row.get("title") or "").strip()
        for entry in _qas_entries(row):
            annotators = [
                _parse_annotator(a)
                for a in _as_list(entry.get("answers"))
                if isinstance(a, Mapping)
            ]
            stratum = label(annotators)
            if stratum is None:
                continue
            first = annotators[0]
            questions.append(
                PaperQuestion(
                    id=str(entry.get("question_id") or f"{paper_id}:{len(questions)}"),
                    stratum=stratum,
                    paper_id=paper_id,
                    question=str(entry.get("question") or "").strip(),
                    reference_answer=None if stratum == "unanswerable" else reference_answer(first),
                    evidence=first.evidence if stratum == "answerable" else (),
                    answer_type=answer_type_of(first) if stratum == "answerable" else "none",
                    title=title,
                )
            )
    return questions


def candidate_papers(questions: Sequence[PaperQuestion]) -> list[str]:
    """Paper ids that hold at least one unanimous-unanswerable question (spec corpus)."""
    unanswerable_papers = {q.paper_id for q in questions if q.stratum == "unanswerable"}
    return sorted(unanswerable_papers)


def papers_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[Paper]:
    return [
        Paper(paper_id=str(r.get("id") or "").strip(), title=str(r.get("title") or "").strip())
        for r in rows
        if str(r.get("id") or "").strip()
    ]


def full_text_sections(row: Mapping[str, Any]) -> list[tuple[str, list[str]]]:
    """`(section_name, paragraphs)` from a Qasper `full_text` field."""
    full = row.get("full_text")
    if not isinstance(full, Mapping):
        return []
    names = [str(n) for n in _as_list(full.get("section_name"))]
    paragraphs = _as_list(full.get("paragraphs"))
    out: list[tuple[str, list[str]]] = []
    for i, name in enumerate(names):
        paras = paragraphs[i] if i < len(paragraphs) else []
        texts = [str(p).strip() for p in _as_list(paras) if str(p).strip()]
        out.append((name, texts))
    return out


def read_parquet(path: Path) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    return pq.read_table(path).to_pylist()


class QasperSource:
    info = INFO
    extra_infos: tuple[DatasetInfo, ...] = (ARXIV_INFO,)

    async def load(self, fetcher: DatasetFetcher) -> Sequence[PaperQuestion]:
        rows = read_parquet(await fetcher.file(INFO, TEST_FILE))
        questions = parse_rows(rows)
        paper_ids = set(candidate_papers(questions))
        # Keep answerable + unanswerable that share the 62-paper corpus.
        return [q for q in questions if q.paper_id in paper_ids]


SOURCE = QasperSource()
