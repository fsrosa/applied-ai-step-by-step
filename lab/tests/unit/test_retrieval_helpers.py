"""EXT-18: tokenize, RRF fusion, chunkers, keyword_index kwargs."""

from __future__ import annotations

from lab.adapters.bm25_index import Bm25Index, tokenize
from lab.adapters.tokens import CharCounter
from lab.ports import KeywordDoc
from lab.retrieval.chunking import Section, fixed_windows, recursive_split, section_chunks
from lab.retrieval.fusion import rrf
from lab.retrieval.tokenize import bm25_tokens


def test_bm25_tokens_keep_hyphenated_terms() -> None:
    tokens = bm25_tokens("IL-6 and H3K27 regulation of IL-2")
    assert "il-6" in tokens and "il-2" in tokens and "h3k27" in tokens
    assert "il" not in tokens  # would split under the default tokenizer


def test_default_tokenizer_still_splits_hyphens() -> None:
    assert tokenize("IL-6") == ["il", "6"]


def test_rrf_is_order_invariant_for_identical_rankings() -> None:
    a = ["d1", "d2", "d3"]
    b = ["d2", "d1", "d4"]
    fused = dict(rrf([a, b], k=60))
    fused_swapped = dict(rrf([b, a], k=60))
    # Scores are order-invariant; tie-break order follows first appearance.
    assert fused == fused_swapped


def test_chunkers_never_exceed_max_tokens() -> None:
    counter = CharCounter()
    text = "word " * 200
    for chunk in fixed_windows(text, counter.count, size=40, overlap=10):
        assert counter.count(chunk) <= 40
    for chunk in recursive_split(text, counter.count, max_tokens=40):
        assert counter.count(chunk) <= 40
    sections = [
        Section("short intro", ("Intro",)),
        Section("row1\nrow2\nrow3\nrow4", ("Tables", "Results"), kind="table"),
    ]
    for chunk, path in section_chunks(sections, counter.count, max_tokens=30):
        assert counter.count(chunk) <= 30
        assert isinstance(path, tuple)


def test_keyword_index_accepts_k1_b_and_tokenizer() -> None:
    index = Bm25Index(k1=1.2, b=0.5, tokenizer=bm25_tokens)
    index.add([KeywordDoc(id="1", text="IL-6 signalling in cells")])
    hits = index.search("IL-6", k=1)
    assert hits and hits[0].id == "1"
