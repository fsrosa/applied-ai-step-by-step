from __future__ import annotations

from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.lessons.rag_hybrid_rerank.metrics import METRICS
from lab.lessons.rag_hybrid_rerank.scoring import RagOutput, capped_recall, mrr_at, score
from tests.builders import PRICING, call, sample
from tests.lessons.rag_hybrid_rerank.fixtures import fixture_questions


def test_recall_is_capped_at_k_when_a_question_has_more_relevant_abstracts_than_slots() -> None:
    relevant = set(range(20))
    retrieved = list(range(10))
    assert capped_recall(retrieved, relevant, k=10) == 1.0
    assert capped_recall([0, 1, 99], relevant, k=10) == 0.2


def test_mrr_is_zero_when_nothing_relevant_is_retrieved() -> None:
    assert mrr_at([9, 8, 7], {1, 2, 3}, k=10) == 0.0
    assert mrr_at([9, 1, 7], {1, 2, 3}, k=10) == 0.5


def test_score_copies_judge_eval_and_rare_flag() -> None:
    q = fixture_questions()[0]
    out = RagOutput(
        question=q.question,
        retrieved=list(q.relevant_ids)[:10],
        rare_terms=["Neu5Gc"],
        answer="yes",
        eval={"faithfulness": 0.8, "answer_correctness": 0.5},
    )
    scores = score(q, out)
    assert scores["has_rare_term"] is True
    assert scores["faithfulness"] == 0.8
    assert scores["answer_correctness"] == 0.5
    assert scores["recall_at_10"] == 1.0


def test_generation_metrics_are_null_for_retrieval_only_variants() -> None:
    records = [
        sample(
            "1",
            scores={"recall_at_10": 0.5, "mrr": 0.5, "has_rare_term": False},
            calls=[],
            wall_ms=5,
        ).model_copy(update={"stages": {"retrieval": [5.0]}}),
        sample(
            "2",
            scores={"recall_at_10": 0.4, "mrr": 0.25, "has_rare_term": True},
            calls=[],
            wall_ms=4,
        ).model_copy(update={"stages": {"retrieval": [4.0]}}),
    ]
    metrics = aggregate_variant(records, METRICS, AggregationContext(pricing=PRICING))
    assert metrics["faithfulness"] is None
    assert metrics["answer_correctness"] is None
    assert metrics["latency_p50_ms"] is None
    assert metrics["cost_per_1k_usd"] is None
    assert metrics["recall_at_10"] == 0.45


def test_generation_metrics_aggregate_when_generator_ran() -> None:
    records = [
        sample(
            "1",
            scores={
                "recall_at_10": 0.5,
                "mrr": 0.5,
                "has_rare_term": False,
                "faithfulness": 0.8,
                "answer_correctness": 0.6,
            },
            calls=[call(role="generator"), call(role="embedder", kind="embed", completion=0)],
        ).model_copy(update={"stages": {"retrieval": [200.0]}})
    ]
    metrics = aggregate_variant(records, METRICS, AggregationContext(pricing=PRICING))
    assert metrics["faithfulness"] == 0.8
    assert metrics["answer_correctness"] == 0.6
    assert metrics["latency_p50_ms"] is not None
