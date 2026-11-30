"""BioASQ Task 11b (rag-mini-bioasq): questions with reference answers and the abstract corpus."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from lab.lesson_api import DatasetInfo
from lab.ports import DatasetFetcher

QUESTIONS_FILE = "question-answer-passages/test-00000-of-00001.parquet"
CORPUS_FILE = "text-corpus/test-00000-of-00001.parquet"
MIN_PASSAGE_CHARS = 20

INFO = DatasetInfo(
    name="BioASQ Task 11b (rag-mini-bioasq subset)",
    url="https://huggingface.co/datasets/enelpol/rag-mini-bioasq",
    license="CC-BY-2.5",
    revision="8a845907dc1cff31d42fa6f7bb9c6eef5f3ae6f6",
    subset="test questions; corpus = the abstracts relevant to any test question",
    redistributable=True,
    hf_repo="enelpol/rag-mini-bioasq",
    files=(QUESTIONS_FILE, CORPUS_FILE),
)


class BioAsqSample(BaseModel, frozen=True):
    id: str
    stratum: str = ""
    question: str
    reference_answer: str
    relevant_ids: frozenset[int]


class Passage(BaseModel, frozen=True):
    pmid: int
    text: str


def parse_questions(rows: Iterable[Mapping[str, Any]]) -> list[BioAsqSample]:
    return [
        BioAsqSample(
            id=str(r["id"]),
            question=str(r["question"]).strip(),
            reference_answer=str(r["answer"]).strip(),
            relevant_ids=frozenset(int(i) for i in r["relevant_passage_ids"]),
        )
        for r in rows
    ]


def build_corpus(
    passages: Iterable[Mapping[str, Any]], questions: Sequence[BioAsqSample]
) -> list[Passage]:
    """The abstracts judged relevant to any question, minus near-empty ones, sorted by PMID."""
    wanted = set().union(*(q.relevant_ids for q in questions)) if questions else set()
    corpus = [
        Passage(pmid=int(p["id"]), text=str(p["passage"]).strip())
        for p in passages
        if int(p["id"]) in wanted and len(str(p["passage"]).strip()) >= MIN_PASSAGE_CHARS
    ]
    return sorted(corpus, key=lambda p: p.pmid)


def read_parquet(path: Path) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    rows: list[dict[str, Any]] = pq.read_table(path).to_pylist()
    return rows


class BioAsqSource:
    info = INFO

    async def load(self, fetcher: DatasetFetcher) -> Sequence[BioAsqSample]:
        return parse_questions(read_parquet(await fetcher.file(INFO, QUESTIONS_FILE)))


async def load_corpus(fetcher: DatasetFetcher) -> tuple[list[BioAsqSample], list[Passage]]:
    """Every test question (not only the selected ones) and the corpus built from them."""
    questions = parse_questions(read_parquet(await fetcher.file(INFO, QUESTIONS_FILE)))
    passages = read_parquet(await fetcher.file(INFO, CORPUS_FILE))
    return questions, build_corpus(passages, questions)
