from __future__ import annotations

from lab.lessons.chunking_ocr_ingestion.pages import (
    PageRef,
    PageText,
    cer,
    needs_ocr,
    normalise,
    running_headers,
)


def test_page_needs_ocr_below_200_characters() -> None:
    assert needs_ocr("short")
    assert needs_ocr("x" * 199)
    assert not needs_ocr("x" * 200)
    assert not needs_ocr("  " + ("word " * 50))  # whitespace-normalised length


def test_cer_is_zero_for_identical_text() -> None:
    assert cer("hello world", "hello   world") == 0.0
    assert cer("abc", "abd") == 1 / 3


def test_running_headers_are_detected_when_repeated_on_a_third_of_pages() -> None:
    pages = [PageText(PageRef("d", i), f"FUEL SERVICING\nBody of page {i}") for i in range(10)]
    # header on every page → share 1.0 ≥ 0.3
    headers = running_headers(pages, min_share=0.3)
    assert "FUEL SERVICING" in headers
    assert normalise("Body of page 0") not in headers
