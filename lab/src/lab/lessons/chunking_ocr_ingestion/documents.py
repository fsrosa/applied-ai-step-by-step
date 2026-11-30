"""DocumentRefs for `lab convert` — selection-independent (EXT-14)."""

from __future__ import annotations

from collections.abc import Sequence
from io import BytesIO

from lab.domain.conversion import ConvertOptions
from lab.lesson_api import DocumentRef
from lab.lessons.chunking_ocr_ingestion.dataset import INFO, SUBSET_DOC_IDS, pdf_filename
from lab.lessons.chunking_ocr_ingestion.pages import OCR_MIN_CHARS, needs_ocr
from lab.ports import DatasetFetcher

TEXT_LAYER = ConvertOptions(extractor="pypdf", ocr="off", layout=False)
OCR_ALL = ConvertOptions(extractor="docling", ocr="force", layout=False)
LAYOUT = ConvertOptions(extractor="docling", ocr="auto", layout=True)


def _low_text_pages(data: bytes) -> list[int]:
    """0-based page indexes whose text layer is below the OCR threshold."""
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(data))
    return [
        i
        for i, page in enumerate(reader.pages)
        if needs_ocr(page.extract_text() or "", OCR_MIN_CHARS)
    ]


async def documents(fetcher: DatasetFetcher) -> Sequence[DocumentRef]:
    refs: list[DocumentRef] = []
    for doc_id in SUBSET_DOC_IDS:
        filename = pdf_filename(doc_id)
        path = await fetcher.file(INFO, filename)
        data = path.read_bytes()
        options: list[ConvertOptions] = [TEXT_LAYER, OCR_ALL, LAYOUT]
        for page in _low_text_pages(data):
            options.append(
                ConvertOptions(
                    extractor="docling",
                    ocr="force",
                    layout=False,
                    page_range=(page + 1, page + 1),
                )
            )
        refs.append(DocumentRef(id=doc_id, info=INFO, filename=filename, options=tuple(options)))
    return refs
