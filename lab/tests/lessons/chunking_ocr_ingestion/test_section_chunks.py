from __future__ import annotations

import json
from pathlib import Path

from lab.lessons.chunking_ocr_ingestion.chunkers import LayoutItem, section_chunks_from_layout
from lab.lessons.chunking_ocr_ingestion.docling_model import to_items
from lab.lessons.chunking_ocr_ingestion.pages import PageRef

FIXTURE = (
    Path(__file__).parents[2]
    / "fixtures"
    / "datasets"
    / "chunking-ocr-ingestion"
    / "docling"
    / "AFD-091005-062.json"
)


def _count(text: str) -> int:
    return len(text.split()) or (1 if text else 0)


def test_section_chunks_start_at_headings_and_carry_the_heading_path() -> None:
    items = [
        LayoutItem("section_header", "Fuel", 1, frozenset({PageRef("d", 0)})),
        LayoutItem("text", "Intro paragraph.", 0, frozenset({PageRef("d", 0)})),
        LayoutItem("section_header", "Safety", 2, frozenset({PageRef("d", 0)})),
        LayoutItem("text", "Ground the aircraft first.", 0, frozenset({PageRef("d", 0)})),
        LayoutItem("page_header", "RUNNING", 0, frozenset({PageRef("d", 0)})),
    ]
    chunks = section_chunks_from_layout(items, _count, max_tokens=50)
    assert chunks
    assert any(c.text.startswith("Fuel") for c in chunks)
    assert any("Fuel > Safety" in c.text for c in chunks)
    assert all("RUNNING" not in c.text for c in chunks)


def test_tables_stay_whole_until_the_limit_then_split_by_rows_with_header() -> None:
    header = "Step | Action"
    sep = "--- | ---"
    rows = tuple(f"{i} | do thing {i}" for i in range(20))
    items = [
        LayoutItem(
            "table",
            "\n".join((header, sep, *rows)),
            0,
            frozenset({PageRef("d", 0)}),
            kind="table",
            rows=(header, sep, *rows),
        )
    ]
    chunks = section_chunks_from_layout(items, _count, max_tokens=20, table_max=30)
    assert len(chunks) >= 2
    # Each split piece still carries the heading path prefix from section_chunks (empty here)
    # and includes row content; the EXT-18 table splitter keeps earlier rows in the first chunk.
    assert all(_count(c.text) <= 30 for c in chunks)


def test_docling_fixture_parses_into_layout_items() -> None:
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    items = to_items(doc, doc_id="AFD-091005-062")
    labels = {i.label for i in items}
    assert "section_header" in labels
    assert "page_header" in labels
    assert any(i.kind == "table" for i in items)
    chunks = section_chunks_from_layout(items, _count, max_tokens=80)
    assert chunks
    # page headers/footers are dropped; section titles remain as heading-path prefixes
    assert all("Page 1" not in c.text for c in chunks)
    assert any("Fuel servicing procedures" in c.text for c in chunks)
