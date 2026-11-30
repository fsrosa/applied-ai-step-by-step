"""EXT-14: document conversion cache, adapters and provenance."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import respx

from lab.adapters.converters import (
    CachedConverter,
    DoclingServeConverter,
    FakeConverter,
    PypdfTextExtractor,
)
from lab.domain.conversion import Conversion, ConversionMissing, ConvertOptions
from lab.domain.provenance import models_used
from lab.orchestration.convert import convert_lesson
from tests.builders import manifest, sample
from tests.toy_lesson import LESSON


def _conversion(**kw: object) -> Conversion:
    defaults = dict(
        document={"pages": {"1": {}}},
        text_by_page=["hello"],
        pages=1,
        elapsed_ms=12.0,
        engine="fake-1",
    )
    defaults.update(kw)
    return Conversion.model_validate(defaults)


@pytest.mark.asyncio
async def test_cached_conversion_is_reused_without_calling_the_converter(tmp_path: Path) -> None:
    fake = FakeConverter(default=_conversion())
    cached = CachedConverter(tmp_path, {"docling": fake})
    data = b"%PDF-1.4 fake"
    options = ConvertOptions()
    first = await cached.convert(data, filename="a.pdf", options=options)
    second = await cached.convert(data, filename="a.pdf", options=options)
    assert first == second
    assert len(fake.calls) == 1


@pytest.mark.asyncio
async def test_missing_conversion_without_docling_names_the_command_to_run(tmp_path: Path) -> None:
    cached = CachedConverter(tmp_path, {"docling": None}, lesson_id="capstone-document-qa")
    with pytest.raises(ConversionMissing, match="lab convert"):
        await cached.convert(b"pdf", filename="a.pdf", options=ConvertOptions())


@pytest.mark.asyncio
async def test_lab_convert_converts_only_missing_documents(tmp_path: Path) -> None:
    import dataclasses

    from lab.lesson_api import DatasetInfo, DocumentRef

    info = DatasetInfo(
        name="docs", url="https://example.com", license="MIT", revision="abc", files=("a.pdf",)
    )
    fake = FakeConverter(default=_conversion(elapsed_ms=5.0))
    cached = CachedConverter(tmp_path, {"docling": fake, "pypdf": None})
    options = ConvertOptions()
    data_path = tmp_path / "a.pdf"
    data_path.write_bytes(b"%PDF")

    class Fetcher:
        async def file(self, info: DatasetInfo, filename: str) -> Path:
            return data_path

    async def documents(fetcher: object) -> list[DocumentRef]:
        return [DocumentRef(id="a", info=info, filename="a.pdf", options=(options,))]

    lesson = dataclasses.replace(LESSON, documents=documents)
    first = await convert_lesson(lesson, Fetcher(), cached)
    second = await convert_lesson(lesson, Fetcher(), cached)
    assert first.converted == 1 and first.cached == 0
    assert second.converted == 0 and second.cached == 1
    assert len(fake.calls) == 1


@respx.mock
@pytest.mark.asyncio
async def test_docling_adapter_maps_options_to_form_fields() -> None:
    route = respx.post("http://docling.test/v1/convert/file").mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "success",
                "processing_time": 0.5,
                "document": {
                    "json_content": {
                        "pages": {"1": {}},
                        "texts": [{"text": "hi", "prov": [{"page_no": 1}]}],
                    }
                },
            },
        )
    )
    converter = DoclingServeConverter("http://docling.test", version="1.40.0")
    result = await converter.convert(
        b"%PDF",
        filename="page.pdf",
        options=ConvertOptions(ocr="force", table_mode="fast", page_range=(3, 3)),
    )
    assert result.pages == 1
    assert result.text_by_page == ["hi"]
    assert "docling-serve 1.40.0" in result.engine
    request = route.calls[0].request
    body = request.content.decode()
    assert "force_ocr" in body and "true" in body
    assert "table_mode" in body and "fast" in body
    assert body.count("page_range") >= 2


def test_converter_engines_appear_in_provenance() -> None:
    refs = models_used(
        [sample("a")],
        [manifest()],
        {"generator"},
        converter_engines=["docling-serve 1.40.0 / RapidOCR"],
    )
    assert ("converter", "docling-serve 1.40.0 / RapidOCR") in [(r.role, r.name) for r in refs]


@pytest.mark.asyncio
async def test_pypdf_extractor_reads_text_layer() -> None:
    pytest.importorskip("pypdf")
    from io import BytesIO

    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    buf = BytesIO()
    writer.write(buf)
    extractor = PypdfTextExtractor()
    result = await extractor.convert(
        buf.getvalue(), filename="blank.pdf", options=ConvertOptions(extractor="pypdf")
    )
    assert result.pages == 1
    assert result.engine.startswith("pypdf ")
