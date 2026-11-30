"""Page text helpers: OCR routing, normalisation, running headers, CER (pure)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

OCR_MIN_CHARS = 200
HEADER_MIN_SHARE = 0.3


@dataclass(frozen=True)
class PageRef:
    doc_id: str
    page: int  # 0-based

    def key(self) -> str:
        return f"{self.doc_id}:{self.page}"


@dataclass(frozen=True)
class PageText:
    ref: PageRef
    text: str


def normalise(text: str) -> str:
    return " ".join(text.split())


def needs_ocr(text: str, min_chars: int = OCR_MIN_CHARS) -> bool:
    return len(normalise(text)) < min_chars


def running_headers(doc_pages: Sequence[PageText], min_share: float = HEADER_MIN_SHARE) -> set[str]:
    """Lines that appear (normalised) on at least `min_share` of the document's pages."""
    if not doc_pages:
        return set()
    counts: Counter[str] = Counter()
    for page in doc_pages:
        seen: set[str] = set()
        for line in page.text.splitlines():
            key = normalise(line)
            if key and key not in seen:
                seen.add(key)
                counts[key] += 1
    threshold = min_share * len(doc_pages)
    return {line for line, n in counts.items() if n >= threshold}


def header_chunk_share(chunks: Sequence[str], headers: set[str]) -> float:
    """Share of chunks whose text contains at least one running header line."""
    if not chunks:
        return 0.0
    if not headers:
        return 0.0
    hits = 0
    for chunk in chunks:
        norm = normalise(chunk)
        if any(h in norm for h in headers):
            hits += 1
    return hits / len(chunks)


def cer(ocr: str, reference: str) -> float:
    """Character error rate (Levenshtein / |reference|) on whitespace-normalised text."""
    a, b = normalise(ocr), normalise(reference)
    if not b:
        return 0.0 if not a else 1.0
    from rapidfuzz.distance import Levenshtein

    return Levenshtein.distance(a, b) / len(b)
