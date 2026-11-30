"""DoclingDocument JSON → `Section`s for EXT-18 `section_chunks` (local to this lesson)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lab.retrieval.chunking import Section


def _table_text(table: Mapping[str, Any]) -> str:
    data = table.get("data")
    if not isinstance(data, Mapping):
        return str(table.get("text") or "")
    cells = data.get("table_cells")
    n_rows = int(data.get("num_rows") or 0)
    n_cols = int(data.get("num_cols") or 0)
    if not isinstance(cells, list) or n_rows <= 0 or n_cols <= 0:
        return str(table.get("text") or "")
    grid: list[list[str]] = [[""] * n_cols for _ in range(n_rows)]
    for cell in cells:
        if not isinstance(cell, Mapping):
            continue
        r0 = int(cell.get("start_row_offset_idx") or 0)
        c0 = int(cell.get("start_col_offset_idx") or 0)
        if 0 <= r0 < n_rows and 0 <= c0 < n_cols:
            grid[r0][c0] = str(cell.get("text") or "").strip()
    return "\n".join(" | ".join(row) for row in grid)


def sections_from_docling(document: Mapping[str, Any]) -> list[Section]:
    """Reading-order sections with heading paths; page headers/footers dropped."""
    path: list[str] = []
    out: list[Section] = []
    buf: list[str] = []

    def flush() -> None:
        nonlocal buf
        if not buf:
            return
        out.append(Section("\n".join(buf), tuple(path)))
        buf = []

    texts = document.get("texts")
    if isinstance(texts, list):
        for raw in texts:
            if not isinstance(raw, Mapping) or not isinstance(raw.get("text"), str):
                continue
            label = str(raw.get("label") or "text")
            if label in {"page_header", "page_footer"}:
                continue
            if label == "section_header":
                flush()
                level = max(int(raw.get("level") or 1), 1)
                path = [*path[: level - 1], raw["text"].strip()]
                continue
            buf.append(raw["text"])
    flush()

    tables = document.get("tables")
    if isinstance(tables, list):
        for raw in tables:
            if isinstance(raw, Mapping):
                body = _table_text(raw).strip()
                if body:
                    out.append(Section(body, tuple(path), kind="table"))
    return out


def sections_from_qasper_full_text(sections: Sequence[tuple[str, list[str]]]) -> list[Section]:
    """Qasper `full_text` fallback: one Section per named paragraph group."""
    out: list[Section] = []
    for name, paragraphs in sections:
        path = (name,) if name else ()
        body = "\n\n".join(paragraphs).strip()
        if body:
            out.append(Section(body, path))
    return out
