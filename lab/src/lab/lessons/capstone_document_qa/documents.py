"""Offline `lab convert` document list: all 62 candidate papers (selection-independent)."""

from __future__ import annotations

from collections.abc import Sequence

from lab.domain.conversion import ConvertOptions
from lab.lesson_api import DocumentRef
from lab.lessons.capstone_document_qa.dataset import (
    ARXIV_INFO,
    INFO,
    TEST_FILE,
    candidate_papers,
    parse_rows,
    read_parquet,
)
from lab.ports import DatasetFetcher

PYPDF_OPTS = ConvertOptions(extractor="pypdf", ocr="off")
DOCLING_OPTS = ConvertOptions(extractor="docling", ocr="off", table_mode="fast", layout=True)


def pdf_url(paper_id: str) -> str:
    """Pinned arXiv v1 PDF URL (Qasper ids are arXiv ids)."""
    return f"https://arxiv.org/pdf/{paper_id}v1"


async def documents(fetcher: DatasetFetcher) -> Sequence[DocumentRef]:
    rows = read_parquet(await fetcher.file(INFO, TEST_FILE))
    questions = parse_rows(rows)
    paper_ids = candidate_papers(questions)
    return [
        DocumentRef(
            id=paper_id,
            info=ARXIV_INFO,
            filename=pdf_url(paper_id),
            options=(PYPDF_OPTS, DOCLING_OPTS),
        )
        for paper_id in paper_ids
    ]
