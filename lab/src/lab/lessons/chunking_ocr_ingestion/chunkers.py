"""Page-aware chunkers built on EXT-18 string splitters (pure)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from lab.lessons.chunking_ocr_ingestion.pages import PageRef, PageText
from lab.retrieval.chunking import Section, fixed_windows, recursive_split, section_chunks

TokenCounter = Callable[[str], int]


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    pages: frozenset[PageRef]
    tokens: int


@dataclass(frozen=True)
class LayoutItem:
    label: str
    text: str
    level: int
    pages: frozenset[PageRef]
    kind: str = "text"  # "text" | "table"
    rows: tuple[str, ...] = ()  # markdown rows for tables


def _words_with_pages(doc_pages: Sequence[PageText]) -> list[tuple[str, PageRef]]:
    out: list[tuple[str, PageRef]] = []
    for page in doc_pages:
        for word in page.text.split():
            out.append((word, page.ref))
    return out


def _find_subsequence(haystack: Sequence[str], needle: Sequence[str], from_idx: int) -> int:
    start = max(0, from_idx)
    n = len(needle)
    if n == 0:
        return start
    for i in range(start, len(haystack) - n + 1):
        if list(haystack[i : i + n]) == list(needle):
            return i
    return -1


def fixed_page_windows(
    doc_pages: Sequence[PageText],
    count: TokenCounter,
    *,
    max_tokens: int,
    overlap: int = 0,
    id_prefix: str = "c",
) -> list[Chunk]:
    """Fixed token windows over concatenated pages; a window may span page boundaries."""
    tagged = _words_with_pages(doc_pages)
    if not tagged:
        return []
    words = [w for w, _ in tagged]
    pages = [p for _, p in tagged]
    text = " ".join(words)
    windows = fixed_windows(text, count, size=max_tokens, overlap=overlap)
    chunks: list[Chunk] = []
    cursor = 0
    for i, window in enumerate(windows):
        win_words = window.split()
        n = len(win_words)
        start = cursor
        if overlap > 0 and i > 0:
            found = _find_subsequence(words, win_words, cursor - n)
            if found >= 0:
                start = found
        end = start + n
        chunks.append(
            Chunk(
                id=f"{id_prefix}{i}",
                text=window,
                pages=frozenset(pages[start:end]),
                tokens=count(window),
            )
        )
        cursor = end
    return chunks


def recursive_page_split(
    doc_pages: Sequence[PageText],
    count: TokenCounter,
    *,
    max_tokens: int,
    overlap: int = 0,
    separators: Sequence[str] = ("\n\n", "\n", ". ", " ", ""),
    id_prefix: str = "c",
) -> list[Chunk]:
    """Recursive structure-first split; optional overlap re-attaches the previous tail."""
    if not doc_pages:
        return []
    parts: list[str] = []
    spans: list[tuple[int, int, PageRef]] = []
    pos = 0
    for i, page in enumerate(doc_pages):
        if i:
            parts.append("\n\n")
            pos += 2
        start = pos
        parts.append(page.text)
        pos += len(page.text)
        spans.append((start, pos, page.ref))
    text = "".join(parts)
    pieces = recursive_split(text, count, max_tokens=max_tokens, separators=separators)
    if overlap > 0 and len(pieces) > 1:
        pieces = _apply_overlap(pieces, count, overlap)
    chunks: list[Chunk] = []
    search_from = 0
    for i, piece in enumerate(pieces):
        idx = text.find(piece, search_from)
        if idx < 0:
            idx = text.find(piece)
        start = idx if idx >= 0 else search_from
        end = start + len(piece)
        page_set = frozenset(ref for s, e, ref in spans if e > start and s < end)
        chunks.append(Chunk(id=f"{id_prefix}{i}", text=piece, pages=page_set, tokens=count(piece)))
        search_from = max(end - (len(piece) // 4 if overlap else 0), search_from + 1)
    return chunks


def _apply_overlap(pieces: Sequence[str], count: TokenCounter, overlap: int) -> list[str]:
    out: list[str] = [pieces[0]]
    for piece in pieces[1:]:
        prev_words = out[-1].split()
        tail: list[str] = []
        for w in reversed(prev_words):
            candidate = " ".join([w, *tail]) if tail else w
            if count(candidate) > overlap:
                break
            tail = [w, *tail]
        out.append((" ".join(tail) + " " + piece).strip() if tail else piece)
    return out


def sections_from_layout(items: Sequence[LayoutItem]) -> list[tuple[Section, frozenset[PageRef]]]:
    """Reading-order layout → Sections with heading paths; page headers/footers dropped."""
    path: list[str] = []
    out: list[tuple[Section, frozenset[PageRef]]] = []
    buf: list[str] = []
    buf_pages: set[PageRef] = set()

    def flush() -> None:
        nonlocal buf, buf_pages
        if not buf:
            return
        out.append((Section("\n".join(buf), tuple(path)), frozenset(buf_pages)))
        buf, buf_pages = [], set()

    for item in items:
        if item.label in {"page_header", "page_footer"}:
            continue
        if item.label == "section_header":
            flush()
            level = max(item.level, 1)
            path = [*path[: level - 1], item.text.strip()]
            continue
        if item.kind == "table" or item.label == "table":
            flush()
            body = "\n".join(item.rows) if item.rows else item.text
            out.append((Section(body, tuple(path), kind="table"), item.pages))
            continue
        buf.append(item.text)
        buf_pages |= set(item.pages)
    flush()
    return out


def section_chunks_from_layout(
    items: Sequence[LayoutItem],
    count: TokenCounter,
    *,
    max_tokens: int,
    table_max: int = 800,
    id_prefix: str = "c",
) -> list[Chunk]:
    """Section chunks with heading-path prefixes and page provenance."""
    chunks: list[Chunk] = []
    for section, pages in sections_from_layout(items):
        cap = table_max if section.kind == "table" else max_tokens
        for text, _path in section_chunks([section], count, max_tokens=cap):
            chunks.append(
                Chunk(
                    id=f"{id_prefix}{len(chunks)}",
                    text=text,
                    pages=pages,
                    tokens=count(text),
                )
            )
    return chunks
