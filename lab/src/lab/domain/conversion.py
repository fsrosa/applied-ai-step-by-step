"""Document conversion (PDF -> text and DoclingDocument JSON) as data: options, results, cache
keys, and the page text of a DoclingDocument. Adapters live in `adapters/converters.py`."""

from __future__ import annotations

import hashlib
import json
from typing import Literal, Self

from pydantic import model_validator

from lab.domain.types import JSON, Record


class ConversionMissing(RuntimeError):
    """A conversion is not cached and no converter can produce it now."""


class ConversionFailed(RuntimeError):
    """The converter answered but could not convert the document."""


class ConvertOptions(Record):
    # "pypdf": the in-process text layer; "docling": docling-serve (layout model, OCR)
    extractor: Literal["docling", "pypdf"] = "docling"
    ocr: Literal["off", "auto", "force"] = "off"
    table_mode: Literal["fast", "accurate"] = "fast"
    layout: bool = True
    page_range: tuple[int, int] | None = None  # 1-based, inclusive

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.page_range is not None:
            first, last = self.page_range
            if not 1 <= first <= last:
                raise ValueError(f"page_range must be 1-based and ordered: {self.page_range}")
        if self.extractor == "pypdf" and self.ocr != "off":
            raise ValueError("the pypdf text layer cannot OCR; use extractor='docling'")
        return self

    def digest(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]

    def describe(self) -> str:
        pages = f", pages {self.page_range[0]}-{self.page_range[1]}" if self.page_range else ""
        if self.extractor == "pypdf":
            return f"pypdf text layer{pages}"
        return f"docling ocr={self.ocr} layout={self.layout} tables={self.table_mode}{pages}"


class Conversion(Record):
    document: JSON  # DoclingDocument JSON (pypdf: {"pages": n})
    text_by_page: list[str]
    pages: int
    elapsed_ms: float  # converter time for this document, not counting the upload
    engine: str  # e.g. "docling-serve 1.40.0 (layout docling_layout_default, OCR RapidOCR)"


def conversion_name(data: bytes, options: ConvertOptions) -> str:
    """File name of a cached conversion: content hash plus options hash."""
    return f"{hashlib.sha256(data).hexdigest()}-{options.digest()}.json"


def docling_text_by_page(document: JSON) -> list[str]:
    """Text per page, in reading order, from a DoclingDocument's `texts` and their provenance.
    Pages without text items stay "" so indexes line up with `pages`."""
    if not isinstance(document, dict):
        raise ConversionFailed("DoclingDocument JSON must be an object")
    pages = document.get("pages")
    numbers = sorted(int(k) for k in pages) if isinstance(pages, dict) else []
    texts: dict[int, list[str]] = {n: [] for n in numbers}
    items = document.get("texts")
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        prov = item.get("prov")
        if not isinstance(prov, list) or not prov or not isinstance(prov[0], dict):
            continue
        page = prov[0].get("page_no")
        text = item["text"]
        if isinstance(page, int) and isinstance(text, str):
            texts.setdefault(page, []).append(text)
    return ["\n".join(texts[n]) for n in sorted(texts)]
