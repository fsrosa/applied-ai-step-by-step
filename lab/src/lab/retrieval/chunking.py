"""Pure text chunkers with an injected token counter (EXT-18)."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    """A document section with an optional heading path (joined with ` > `)."""

    text: str
    heading_path: tuple[str, ...] = ()
    kind: str = "text"  # "text" | "table"


def fixed_windows(text: str, tokens: Callable[[str], int], *, size: int, overlap: int) -> list[str]:
    """Sliding windows of about `size` tokens with `overlap` tokens of shared context."""
    if size <= 0:
        raise ValueError("size must be positive")
    if not 0 <= overlap < size:
        raise ValueError("overlap must be in [0, size)")
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = start + 1
        while end <= len(words) and tokens(" ".join(words[start:end])) <= size:
            end += 1
        end = max(end - 1, start + 1)
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        # Advance so the next window keeps ~overlap tokens of the previous one.
        keep = 0
        advance = end
        for i in range(end - 1, start - 1, -1):
            candidate = " ".join(words[i:end])
            if tokens(candidate) > overlap:
                break
            keep = end - i
            advance = i
        start = advance if keep else end
    return chunks


def recursive_split(
    text: str,
    tokens: Callable[[str], int],
    *,
    max_tokens: int,
    separators: Sequence[str] = ("\n\n", "\n", ". ", " ", ""),
) -> list[str]:
    """Split on the coarsest separator that keeps every piece under `max_tokens`."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    text = text.strip()
    if not text:
        return []
    if tokens(text) <= max_tokens:
        return [text]
    for sep in separators:
        if sep == "":
            # Hard split by characters when nothing else works.
            out: list[str] = []
            buf = ""
            for ch in text:
                if buf and tokens(buf + ch) > max_tokens:
                    out.append(buf)
                    buf = ch
                else:
                    buf += ch
            if buf:
                out.append(buf)
            return out
        if sep not in text:
            continue
        parts = [p for p in text.split(sep) if p.strip()]
        if len(parts) == 1:
            continue
        merged: list[str] = []
        for part in parts:
            pieces = recursive_split(part, tokens, max_tokens=max_tokens, separators=separators)
            for piece in pieces:
                if not merged:
                    merged.append(piece)
                    continue
                candidate = merged[-1] + sep + piece
                if tokens(candidate) <= max_tokens:
                    merged[-1] = candidate
                else:
                    merged.append(piece)
        return merged
    return [text]


def section_chunks(
    items: Sequence[Section],
    tokens: Callable[[str], int],
    *,
    max_tokens: int,
) -> list[tuple[str, tuple[str, ...]]]:
    """Keep the heading path; tables stay whole up to the cap, then split by rows."""
    out: list[tuple[str, tuple[str, ...]]] = []
    for item in items:
        path = item.heading_path
        prefix = " > ".join(path)
        body = item.text.strip()
        if not body:
            continue
        labeled = f"{prefix}\n{body}" if prefix else body
        if tokens(labeled) <= max_tokens:
            out.append((labeled, path))
            continue
        if item.kind == "table":
            rows = body.splitlines()
            buf: list[str] = []
            for row in rows:
                candidate_rows = [*buf, row]
                candidate = (f"{prefix}\n" if prefix else "") + "\n".join(candidate_rows)
                if buf and tokens(candidate) > max_tokens:
                    chunk = (f"{prefix}\n" if prefix else "") + "\n".join(buf)
                    out.append((chunk, path))
                    buf = [row]
                else:
                    buf.append(row)
            if buf:
                chunk = (f"{prefix}\n" if prefix else "") + "\n".join(buf)
                out.append((chunk, path))
            continue
        for piece in recursive_split(body, tokens, max_tokens=max_tokens):
            labeled_piece = f"{prefix}\n{piece}" if prefix else piece
            if tokens(labeled_piece) <= max_tokens:
                out.append((labeled_piece, path))
            else:
                windows = fixed_windows(piece, tokens, size=max_tokens, overlap=max_tokens // 4)
                for window in windows:
                    labeled_window = f"{prefix}\n{window}" if prefix else window
                    out.append((labeled_window, path))
    return out
