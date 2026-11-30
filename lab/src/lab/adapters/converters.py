"""Document converters: Docling Serve, pypdf text layer, fake, and the on-disk cache (EXT-14)."""

from __future__ import annotations

import importlib.metadata
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx

from lab.domain.conversion import (
    Conversion,
    ConversionFailed,
    ConversionMissing,
    ConvertOptions,
    conversion_name,
    docling_text_by_page,
)
from lab.ports import DocumentConverter

log = logging.getLogger(__name__)

DOCLING_ENGINE_PREFIX = "docling-serve"


def _pypdf_version() -> str:
    try:
        return importlib.metadata.version("pypdf")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


class PypdfTextExtractor:
    """In-process PDF text layer. Ignores OCR / layout options (rejected on ConvertOptions)."""

    @property
    def engine_id(self) -> str:
        return f"pypdf-{_pypdf_version()}"

    async def convert(self, data: bytes, *, filename: str, options: ConvertOptions) -> Conversion:
        if options.extractor != "pypdf":
            raise ConversionFailed("PypdfTextExtractor only handles extractor='pypdf'")
        import time
        from io import BytesIO

        from pypdf import PdfReader

        started = time.perf_counter()
        reader = PdfReader(BytesIO(data))
        pages = list(reader.pages)
        if options.page_range is not None:
            first, last = options.page_range
            pages = pages[first - 1 : last]
        texts = [(p.extract_text() or "") for p in pages]
        elapsed = (time.perf_counter() - started) * 1000
        return Conversion(
            document={"pages": len(texts)},
            text_by_page=texts,
            pages=len(texts),
            elapsed_ms=round(elapsed, 3),
            engine=f"pypdf {_pypdf_version()}",
        )


class DoclingServeConverter:
    """`POST /v1/convert/file` against docling-serve (profile `ocr`)."""

    def __init__(
        self,
        url: str,
        *,
        http: httpx.AsyncClient | None = None,
        timeout_s: float = 300.0,
        version: str = "1.40.0",
        ocr_engine: str = "RapidOCR",
    ) -> None:
        self._url = url.rstrip("/")
        self._http = http
        self._timeout_s = timeout_s
        self._version = version
        self._ocr_engine = ocr_engine

    @property
    def engine_id(self) -> str:
        return f"{DOCLING_ENGINE_PREFIX}-{self._version}"

    def _form(self, options: ConvertOptions) -> list[tuple[str, str]]:
        fields: list[tuple[str, str]] = [
            ("to_formats", "json"),
            ("table_mode", options.table_mode),
            ("image_export_mode", "placeholder"),
            ("do_pdf_heading_hierarchy", "true" if options.layout else "false"),
        ]
        if options.ocr == "off":
            fields.append(("do_ocr", "false"))
        elif options.ocr == "force":
            fields.extend([("do_ocr", "true"), ("force_ocr", "true"), ("ocr_preset", "rapidocr")])
        else:  # auto
            fields.extend([("do_ocr", "true"), ("force_ocr", "false"), ("ocr_preset", "rapidocr")])
        if options.page_range is not None:
            first, last = options.page_range
            fields.append(("page_range", str(first)))
            fields.append(("page_range", str(last)))
        return fields

    async def convert(self, data: bytes, *, filename: str, options: ConvertOptions) -> Conversion:
        if options.extractor != "docling":
            raise ConversionFailed("DoclingServeConverter only handles extractor='docling'")
        form = self._form(options)
        owns = self._http is None
        client = self._http or httpx.AsyncClient(timeout=self._timeout_s)
        try:
            # Repeated keys (page_range) need a list of multipart parts, not a mapping.
            parts: list[tuple[str, Any]] = [
                ("files", (filename, data, "application/pdf")),
                *((key, (None, value)) for key, value in form),
            ]
            resp = await client.post(f"{self._url}/v1/convert/file", files=parts)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.TimeoutException) as exc:
            raise ConversionMissing(
                f"docling unreachable at {self._url}; run `make ocr-up && lab convert <lesson>`"
                f" ({type(exc).__name__})"
            ) from exc
        finally:
            if owns:
                await client.aclose()
        if resp.status_code >= 400:
            raise ConversionFailed(f"docling HTTP {resp.status_code}: {resp.text[:200]}")
        body = resp.json()
        if body.get("status") not in (None, "success"):
            raise ConversionFailed(f"docling status={body.get('status')!r}: {body.get('errors')}")
        document = (body.get("document") or {}).get("json_content")
        if not isinstance(document, dict):
            raise ConversionFailed("docling response missing document.json_content")
        text_by_page = docling_text_by_page(document)
        pages = document.get("pages")
        page_count = len(pages) if isinstance(pages, dict) else len(text_by_page)
        elapsed = float(body.get("processing_time") or 0.0) * 1000
        engine = (
            f"docling-serve {self._version} / RapidOCR"
            if options.ocr != "off"
            else f"docling-serve {self._version} (layout docling_layout_default)"
        )
        return Conversion(
            document=document,
            text_by_page=text_by_page,
            pages=page_count,
            elapsed_ms=round(elapsed, 3),
            engine=engine,
        )


class FakeConverter:
    """Returns recorded fixtures keyed by filename (or a single canned Conversion)."""

    def __init__(
        self,
        fixtures: Mapping[str, Conversion] | None = None,
        *,
        default: Conversion | None = None,
        engine_id: str = "fake-1",
    ) -> None:
        self._fixtures = dict(fixtures or {})
        self._default = default
        self._engine_id = engine_id
        self.calls: list[tuple[str, ConvertOptions]] = []

    @property
    def engine_id(self) -> str:
        return self._engine_id

    async def convert(self, data: bytes, *, filename: str, options: ConvertOptions) -> Conversion:
        self.calls.append((filename, options))
        hit = self._fixtures.get(filename) or self._default
        if hit is None:
            raise ConversionMissing(f"no fake conversion for {filename!r}")
        return hit


class CachedConverter:
    """On-disk conversion cache under `artifacts/conversions/<engine-id>/`."""

    def __init__(
        self,
        root: Path,
        converters: Mapping[str, DocumentConverter | None],
        *,
        lesson_id: str = "",
    ) -> None:
        self.root = root
        self._converters = dict(converters)
        self.lesson_id = lesson_id

    def _path(self, engine_id: str, data: bytes, options: ConvertOptions) -> Path:
        return self.root / engine_id / conversion_name(data, options)

    def cached(self, data: bytes, options: ConvertOptions) -> Conversion | None:
        converter = self._converters.get(options.extractor)
        if converter is None:
            # Still look under every known engine dir (lab convert may have used another).
            for engine_id in [*(c.engine_id for c in self._converters.values() if c), "unknown"]:
                path = self._path(engine_id, data, options)
                if path.is_file():
                    return Conversion.model_validate_json(path.read_text(encoding="utf-8"))
            return None
        path = self._path(converter.engine_id, data, options)
        if not path.is_file():
            return None
        return Conversion.model_validate_json(path.read_text(encoding="utf-8"))

    def store(self, data: bytes, options: ConvertOptions, conversion: Conversion) -> Path:
        converter = self._converters.get(options.extractor)
        engine_id = converter.engine_id if converter is not None else "unknown"
        path = self._path(engine_id, data, options)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(conversion.model_dump_json(indent=2) + "\n", encoding="utf-8")
        return path

    async def convert(self, data: bytes, *, filename: str, options: ConvertOptions) -> Conversion:
        hit = self.cached(data, options)
        if hit is not None:
            return hit
        converter = self._converters.get(options.extractor)
        if converter is None:
            raise ConversionMissing(
                f"no cached conversion for {filename} ({options.describe()});"
                f" run `make ocr-up && lab convert {self.lesson_id or '<lesson>'}`"
            )
        try:
            conversion = await converter.convert(data, filename=filename, options=options)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise ConversionMissing(
                f"converter unreachable for {filename};"
                f" run `make ocr-up && lab convert {self.lesson_id or '<lesson>'}`"
                f" ({type(exc).__name__})"
            ) from exc
        self.store(data, options, conversion)
        return conversion

    def missing(self, data: bytes, options: ConvertOptions) -> bool:
        return self.cached(data, options) is None
