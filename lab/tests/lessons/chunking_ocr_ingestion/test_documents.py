from __future__ import annotations

from pathlib import Path

import pytest

import lab.lessons.chunking_ocr_ingestion.documents as documents_mod
from lab.domain.conversion import ConvertOptions
from lab.lessons.chunking_ocr_ingestion.dataset import INFO
from lab.lessons.chunking_ocr_ingestion.documents import TEXT_LAYER, documents
from tests.lessons.chunking_ocr_ingestion.fixtures import DATASET_DIR, FixtureFiles


@pytest.mark.asyncio
async def test_documents_do_not_depend_on_the_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents_mod, "SUBSET_DOC_IDS", ("AFD-091005-062",))

    class CountingFetcher(FixtureFiles):
        def __init__(self) -> None:
            super().__init__()
            self.calls: list[str] = []

        async def file(self, info: object, filename: str) -> Path:
            self.calls.append(filename)
            return await super().file(info, filename)

    fetcher = CountingFetcher()
    refs = await documents(fetcher)
    assert len(refs) == 1
    ref = refs[0]
    assert ref.id == "AFD-091005-062"
    assert ref.info is INFO
    assert TEXT_LAYER in ref.options
    assert any(o.ocr == "force" and o.layout is False and o.page_range for o in ref.options)
    # Low-text page 2 (0-based 1) should get a single-page OCR option.
    page_opts = [o for o in ref.options if o.page_range == (2, 2)]
    assert page_opts
    assert ConvertOptions(extractor="docling", ocr="force", layout=False, page_range=(2, 2)) in (
        page_opts
    )
    assert fetcher.calls == ["pdfs/AFD-091005-062.pdf"]


def test_fixture_pdf_has_a_low_text_page() -> None:
    from io import BytesIO

    from pypdf import PdfReader

    from lab.lessons.chunking_ocr_ingestion.pages import needs_ocr

    reader = PdfReader(BytesIO((DATASET_DIR / "AFD-091005-062.pdf").read_bytes()))
    texts = [(p.extract_text() or "") for p in reader.pages]
    assert len(texts) == 2
    assert not needs_ocr(texts[0])
    assert needs_ocr(texts[1])
