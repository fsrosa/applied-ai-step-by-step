"""Minimal frozen view of DoclingDocument JSON → layout items (pure)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lab.lessons.chunking_ocr_ingestion.chunkers import LayoutItem
from lab.lessons.chunking_ocr_ingestion.pages import PageRef


def _page_refs(doc_id: str, prov: Any) -> frozenset[PageRef]:
    pages: set[PageRef] = set()
    if not isinstance(prov, list):
        return frozenset()
    for entry in prov:
        if not isinstance(entry, dict):
            continue
        page = entry.get("page_no")
        if isinstance(page, int):
            # Docling page_no is 1-based; dataset pages are 0-based.
            pages.add(PageRef(doc_id, page - 1))
    return frozenset(pages)


def _table_rows(table: Mapping[str, Any]) -> tuple[str, ...]:
    data = table.get("data")
    if not isinstance(data, Mapping):
        return ()
    cells = data.get("table_cells")
    n_rows = int(data.get("num_rows") or 0)
    n_cols = int(data.get("num_cols") or 0)
    if not isinstance(cells, list) or n_rows <= 0 or n_cols <= 0:
        return ()
    grid: list[list[str]] = [[""] * n_cols for _ in range(n_rows)]
    for cell in cells:
        if not isinstance(cell, Mapping):
            continue
        r0 = int(cell.get("start_row_offset_idx") or 0)
        c0 = int(cell.get("start_col_offset_idx") or 0)
        if 0 <= r0 < n_rows and 0 <= c0 < n_cols:
            grid[r0][c0] = str(cell.get("text") or "").strip()
    # Markdown-ish rows; header repeated by the chunker when splitting.
    lines = [" | ".join(row) for row in grid]
    if len(lines) >= 2:
        sep = " | ".join("---" for _ in range(n_cols))
        return (lines[0], sep, *lines[1:])
    return tuple(lines)


def to_items(document: Mapping[str, Any], *, doc_id: str) -> list[LayoutItem]:
    """Reading-order layout items. Page headers/footers are kept so the chunker can drop them."""
    items: list[LayoutItem] = []
    texts = document.get("texts")
    if isinstance(texts, list):
        for raw in texts:
            if not isinstance(raw, Mapping) or not isinstance(raw.get("text"), str):
                continue
            label = str(raw.get("label") or "text")
            level = int(raw.get("level") or (1 if label == "section_header" else 0))
            items.append(
                LayoutItem(
                    label=label,
                    text=raw["text"],
                    level=level,
                    pages=_page_refs(doc_id, raw.get("prov")),
                    kind="text",
                )
            )
    tables = document.get("tables")
    if isinstance(tables, list):
        for raw in tables:
            if not isinstance(raw, Mapping):
                continue
            rows = _table_rows(raw)
            items.append(
                LayoutItem(
                    label="table",
                    text="\n".join(rows),
                    level=0,
                    pages=_page_refs(doc_id, raw.get("prov")),
                    kind="table",
                    rows=rows,
                )
            )
    return items


def reading_order(items: Sequence[LayoutItem]) -> list[LayoutItem]:
    """Stable order: by first page, then original sequence (already reading order from Docling)."""
    return sorted(items, key=lambda i: (min((p.page for p in i.pages), default=0),))
