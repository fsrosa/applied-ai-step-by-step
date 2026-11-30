from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.text import document_frequencies, has_rare_term, rare_terms
from tests.lessons.rag_hybrid_rerank.fixtures import fixture_passages, fixture_questions


def test_rare_term_detection_ignores_common_words_with_low_df() -> None:
    df = {"the": 1, "il-6": 2, "cancer": 50, "stag2": 1}
    assert rare_terms("Does STAG2 drive cancer?", df) == ["STAG2"]
    assert "cancer" not in rare_terms("Does STAG2 drive cancer?", df)
    # Plain hyphenated English is not an identifier without a digit or two capitals.
    assert rare_terms("Is a pro-drug useful?", {"pro-drug": 1}) == []
    assert has_rare_term("What about IL-6 signalling?", {"il-6": 2})


def test_rare_terms_on_real_bioasq_questions() -> None:
    from lab.lessons.rag_hybrid_rerank.text import bm25_tokens

    corpus = fixture_passages()
    questions = {q.id: q for q in fixture_questions()}
    df = document_frequencies(bm25_tokens(p.text) for p in corpus)
    assert "F105-P" in rare_terms(questions["4456"].question, df)
    assert "MC1R" in rare_terms(questions["2598"].question, df)
    assert not has_rare_term(questions["445"].question, df)
