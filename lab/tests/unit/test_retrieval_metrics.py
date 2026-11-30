import pytest

from lab.domain.retrieval_metrics import hit_rate_at_k, mrr, ndcg_at_k, recall_at_k


def test_recall_counts_relevant_documents_found_in_the_top_k() -> None:
    assert recall_at_k(["d3", "d1", "d9"], {"d1", "d2"}, k=2) == 0.5


def test_k_beyond_the_result_list_uses_what_was_retrieved() -> None:
    assert recall_at_k(["d1"], {"d1", "d2"}, k=10) == 0.5


def test_a_query_with_no_relevant_documents_is_excluded() -> None:
    assert recall_at_k(["d1"], set(), k=5) is None
    assert mrr(["d1"], set()) is None
    assert hit_rate_at_k(["d1"], set(), k=5) is None
    assert ndcg_at_k(["d1"], set(), k=5) is None


def test_mrr_is_the_reciprocal_rank_of_the_first_relevant_document() -> None:
    assert mrr(["d4", "d2", "d1"], {"d1", "d2"}) == 0.5
    assert mrr(["d4"], {"d1"}) == 0.0


def test_hit_rate_is_binary() -> None:
    assert hit_rate_at_k(["d4", "d1"], {"d1"}, k=2) == 1.0
    assert hit_rate_at_k(["d4", "d1"], {"d1"}, k=1) == 0.0


def test_ndcg_is_one_for_a_perfect_ranking_and_lower_otherwise() -> None:
    assert ndcg_at_k(["d1", "d2", "d3"], {"d1", "d2"}, k=3) == 1.0
    assert ndcg_at_k(["d3", "d1", "d2"], {"d1", "d2"}, k=3) == pytest.approx(0.6934, abs=1e-4)
