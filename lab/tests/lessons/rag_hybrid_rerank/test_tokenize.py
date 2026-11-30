from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.text import bm25_tokens


def test_bm25_tokens_keep_gene_symbols_and_interleukins_whole() -> None:
    tokens = bm25_tokens("IL-6 and H3K27me3 regulate Neu5Gc biosynthesis in cells")
    assert "il-6" in tokens
    assert "h3k27me3" in tokens
    assert "neu5gc" in tokens
    assert "and" not in tokens
    assert "in" not in tokens
