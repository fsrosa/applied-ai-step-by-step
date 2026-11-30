from __future__ import annotations

from lab.lessons.rag_hybrid_rerank.dataset import MIN_PASSAGE_CHARS, build_corpus, parse_questions
from tests.lessons.rag_hybrid_rerank.fixtures import fixture_passages, fixture_questions


def test_corpus_is_the_union_of_relevant_passages_minus_empty_ones() -> None:
    questions = fixture_questions()
    wanted = set().union(*(q.relevant_ids for q in questions))
    corpus = fixture_passages()
    assert {p.pmid for p in corpus} == wanted
    assert all(len(p.text) >= MIN_PASSAGE_CHARS for p in corpus)
    assert [p.pmid for p in corpus] == sorted(p.pmid for p in corpus)


def test_build_corpus_drops_near_empty_passages() -> None:
    questions = parse_questions(
        [{"id": 1, "question": "q", "answer": "a", "relevant_passage_ids": [10, 11]}]
    )
    passages = [
        {"id": 10, "passage": "long enough abstract text here"},
        {"id": 11, "passage": "x"},
        {"id": 12, "passage": "unrelated but long enough abstract text"},
    ]
    corpus = build_corpus(passages, questions)
    assert [p.pmid for p in corpus] == [10]
