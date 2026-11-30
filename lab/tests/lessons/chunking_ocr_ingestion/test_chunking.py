from __future__ import annotations

from lab.lessons.chunking_ocr_ingestion.chunkers import fixed_page_windows, recursive_page_split
from lab.lessons.chunking_ocr_ingestion.pages import PageRef, PageText


def _count(text: str) -> int:
    return len(text.split()) or (1 if text else 0)


def test_fixed_windows_cover_every_token_exactly_once_without_overlap() -> None:
    pages = [
        PageText(PageRef("d", 0), " ".join(f"w{i}" for i in range(10))),
        PageText(PageRef("d", 1), " ".join(f"w{i}" for i in range(10, 20))),
    ]
    chunks = fixed_page_windows(pages, _count, max_tokens=5, overlap=0)
    words = [w for c in chunks for w in c.text.split()]
    assert words == [f"w{i}" for i in range(20)]
    assert all(_count(c.text) <= 5 for c in chunks)


def test_a_window_spanning_two_pages_maps_to_both_pages() -> None:
    pages = [
        PageText(PageRef("doc", 0), "alpha beta gamma"),
        PageText(PageRef("doc", 1), "delta epsilon"),
    ]
    chunks = fixed_page_windows(pages, _count, max_tokens=4, overlap=0)
    spanning = [c for c in chunks if len(c.pages) > 1]
    assert spanning, chunks
    assert spanning[0].pages == frozenset({PageRef("doc", 0), PageRef("doc", 1)})


def test_recursive_split_prefers_paragraph_breaks_over_mid_sentence_cuts() -> None:
    pages = [
        PageText(
            PageRef("d", 0),
            "First paragraph stays together with enough words to fill.\n\n"
            "Second paragraph also stays whole when it fits under the cap.",
        )
    ]
    chunks = recursive_page_split(pages, _count, max_tokens=10, overlap=0)
    assert len(chunks) >= 2
    assert "First paragraph" in chunks[0].text
    assert "Second paragraph" in chunks[1].text
    assert "together with enough" in chunks[0].text
    assert "Second paragraph" not in chunks[0].text


def test_overlap_repeats_the_tail_of_the_previous_chunk() -> None:
    pages = [PageText(PageRef("d", 0), " ".join(f"t{i}" for i in range(20)))]
    chunks = recursive_page_split(pages, _count, max_tokens=8, overlap=3)
    assert len(chunks) >= 2
    prev_tail = chunks[0].text.split()[-3:]
    next_head = chunks[1].text.split()[:3]
    assert prev_tail == next_head
