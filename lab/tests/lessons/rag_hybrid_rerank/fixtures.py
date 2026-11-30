"""Committed BioASQ subset and a synthetic LessonResults that satisfies claims C1-C8."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.rag_hybrid_rerank.dataset import (
    CORPUS_FILE,
    QUESTIONS_FILE,
    BioAsqSample,
    Passage,
    build_corpus,
    parse_questions,
    read_parquet,
)
from lab.lessons.rag_hybrid_rerank.metrics import METRICS
from tests.builders import call, manifest, sample

FIXTURES = Path(__file__).parents[2] / "fixtures"
DATASET_DIR = FIXTURES / "datasets" / "rag-hybrid-rerank"
RESULTS_DIR = FIXTURES / "results" / "rag-hybrid-rerank"

METRIC_IDS = [spec.id for spec in METRICS]
METRIC_DEFS = [spec.definition for spec in METRICS]


class FixtureFiles:
    """Serves the committed fixture files under the dataset's locked relative paths."""

    def __init__(self) -> None:
        self._map = {
            QUESTIONS_FILE: DATASET_DIR / "questions.parquet",
            CORPUS_FILE: DATASET_DIR / "passages.parquet",
            # prepare/load_corpus also open the corpus via CORPUS_FILE.
            "text-corpus/test-00000-of-00001.parquet": DATASET_DIR / "passages.parquet",
        }

    async def file(self, info: Any, filename: str) -> Path:
        path = self._map.get(filename)
        if path is None or not path.exists():
            raise FileNotFoundError(filename)
        return path


def fixture_questions() -> list[BioAsqSample]:
    return parse_questions(read_parquet(DATASET_DIR / "questions.parquet"))


def fixture_passages() -> list[Passage]:
    questions = fixture_questions()
    return build_corpus(read_parquet(DATASET_DIR / "passages.parquet"), questions)


def _answering_calls(*, embed_ms: float = 200.0, gen_ms: float = 800.0) -> list[Any]:
    return [
        call(
            role="embedder",
            alias="embed",
            model="qwen3-embedding-8b",
            kind="embed",
            prompt=25,
            completion=0,
            latency_ms=embed_ms,
            ttft_ms=None,
        ),
        call(
            role="generator",
            alias="chat-small",
            model="deepseek-v4.1-flash",
            prompt=2500,
            completion=100,
            latency_ms=gen_ms,
        ),
        call(
            role="judge",
            alias="judge",
            model="gpt-6-luna",
            prompt=2000,
            completion=200,
            latency_ms=1500,
        ),
    ]


def _record(
    sample_id: str,
    *,
    recall: float,
    mrr: float,
    rare: bool,
    retrieval_ms: float,
    answer: str | None = None,
    faithfulness: float | None = None,
    answer_correctness: float | None = None,
    question: str = "Is capmatinib effective for glioblastoma?",
    top_text: str = "Capmatinib showed limited activity.",
    retrieved: list[int] | None = None,
    rare_terms: list[str] | None = None,
    corpus_size: int = 31,
    calls: list[Any] | None = None,
    wall_ms: float = 1000.0,
    rerank_ms: float | None = None,
) -> SampleRecord:
    scores: dict[str, Any] = {
        "recall_at_10": recall,
        "mrr": mrr,
        "has_rare_term": rare,
        "faithfulness": faithfulness,
        "answer_correctness": answer_correctness,
    }
    out = {
        "question": question,
        "retrieved": retrieved or [1, 2, 3],
        "context_ids": (retrieved or [1, 2, 3])[:5],
        "top_text": top_text,
        "rare_terms": rare_terms or (["Neu5Gc"] if rare else []),
        "answer": answer,
        "eval": {
            "faithfulness": faithfulness,
            "answer_correctness": answer_correctness,
        },
        "corpus_size": corpus_size,
    }
    record_calls = list(calls or [])
    if rerank_ms is not None:
        record_calls.insert(
            1,
            call(
                role="reranker",
                alias="rerank",
                model="BAAI/bge-reranker-base",
                kind="rerank",
                prompt=4000,
                completion=0,
                latency_ms=rerank_ms,
                ttft_ms=None,
            ),
        )
    return sample(
        sample_id,
        scores=scores,
        calls=record_calls,
        wall_ms=wall_ms,
    ).model_copy(update={"output": out, "stages": {"retrieval": [retrieval_ms]}})


def recorded_results() -> LessonResults:
    """Synthetic results whose aggregates satisfy C1-C8 and feed scene payloads."""
    # Rare / non-rare vector slices for C1; BM25 rare beat for C2; gap example for scenes.
    vector_records = [
        _record(
            "168",
            recall=0.0,
            mrr=0.0,
            rare=True,
            retrieval_ms=280.0,
            answer="Neu5Gc is a sialic acid.",
            faithfulness=0.9,
            answer_correctness=0.45,
            question="What is the function of Neu5Gc (N-Glycolylneuraminic acid)?",
            top_text="Unrelated abstract about glucose metabolism.",
            rare_terms=["Neu5Gc"],
            calls=_answering_calls(embed_ms=220),
            wall_ms=1200,
        ),
        _record(
            "4456",
            recall=0.2,
            mrr=0.25,
            rare=True,
            retrieval_ms=260.0,
            answer="F105-P is a peptide.",
            faithfulness=0.85,
            answer_correctness=0.4,
            question="What is F105-P?",
            rare_terms=["F105-P"],
            calls=_answering_calls(),
        ),
        _record(
            "445",
            recall=0.7,
            mrr=0.8,
            rare=False,
            retrieval_ms=250.0,
            answer="Histone ubiquitylation is linked to splicing.",
            faithfulness=0.92,
            answer_correctness=0.55,
            question="Is there any relationship between histone ubiquitylation and splicing?",
            calls=_answering_calls(),
        ),
        _record(
            "2791",
            recall=0.65,
            mrr=0.7,
            rare=False,
            retrieval_ms=240.0,
            answer="Evidence for erythropoietin in ALS is mixed.",
            faithfulness=0.88,
            answer_correctness=0.5,
            question="Is erythropoietin effective for treatment of amyotrophic lateral sclerosis?",
            calls=_answering_calls(),
        ),
    ]
    bm25_records = [
        _record(
            "168",
            recall=0.5,
            mrr=0.5,
            rare=True,
            retrieval_ms=8.0,
            question="What is the function of Neu5Gc (N-Glycolylneuraminic acid)?",
            top_text="Neu5Gc is incorporated into mammalian glycoproteins.",
            rare_terms=["Neu5Gc"],
            calls=[],
            wall_ms=10,
        ),
        _record(
            "4456",
            recall=0.8,
            mrr=1.0,
            rare=True,
            retrieval_ms=7.0,
            question="What is F105-P?",
            rare_terms=["F105-P"],
            calls=[],
            wall_ms=9,
        ),
        _record(
            "445",
            recall=0.55,
            mrr=0.6,
            rare=False,
            retrieval_ms=6.0,
            calls=[],
            wall_ms=8,
        ),
        _record(
            "2791",
            recall=0.5,
            mrr=0.55,
            rare=False,
            retrieval_ms=7.0,
            calls=[],
            wall_ms=8,
        ),
    ]
    hybrid_records = [
        _record(
            sid,
            recall=rec,
            mrr=mrr,
            rare=rare,
            retrieval_ms=290.0,
            calls=[
                call(
                    role="embedder",
                    alias="embed",
                    model="qwen3-embedding-8b",
                    kind="embed",
                    prompt=25,
                    completion=0,
                    latency_ms=200,
                    ttft_ms=None,
                )
            ],
            wall_ms=300,
        )
        for sid, rec, mrr, rare in (
            ("168", 0.6, 0.55, True),
            ("4456", 0.85, 0.9, True),
            ("445", 0.75, 0.85, False),
            ("2791", 0.7, 0.75, False),
        )
    ]
    rerank_records = [
        _record(
            sid,
            recall=rec,
            mrr=mrr,
            rare=rare,
            retrieval_ms=900.0,
            answer=answer,
            faithfulness=0.9,
            answer_correctness=ac,
            question=question,
            rare_terms=terms,
            calls=_answering_calls(embed_ms=200, gen_ms=700),
            wall_ms=1800,
            rerank_ms=550.0,
        )
        for sid, rec, mrr, rare, ac, answer, question, terms in (
            (
                "168",
                0.6,
                0.85,
                True,
                0.62,
                "Neu5Gc is a non-human sialic acid.",
                "What is the function of Neu5Gc (N-Glycolylneuraminic acid)?",
                ["Neu5Gc"],
            ),
            (
                "4456",
                0.85,
                1.0,
                True,
                0.58,
                "F105-P is described in the abstracts.",
                "What is F105-P?",
                ["F105-P"],
            ),
            (
                "445",
                0.75,
                0.95,
                False,
                0.7,
                "Ubiquitylation and splicing are related.",
                "Is there any relationship between histone ubiquitylation and splicing?",
                [],
            ),
            (
                "2791",
                0.7,
                0.9,
                False,
                0.65,
                "Erythropoietin has limited evidence in ALS.",
                "Is erythropoietin effective for treatment of amyotrophic lateral sclerosis?",
                [],
            ),
        )
    ]
    depth_records = [
        _record(
            sid,
            recall=rec,
            mrr=mrr,
            rare=rare,
            retrieval_ms=1600.0,
            calls=[
                call(
                    role="embedder",
                    alias="embed",
                    model="qwen3-embedding-8b",
                    kind="embed",
                    prompt=25,
                    completion=0,
                    latency_ms=200,
                    ttft_ms=None,
                ),
                call(
                    role="reranker",
                    alias="rerank",
                    model="BAAI/bge-reranker-base",
                    kind="rerank",
                    prompt=12000,
                    completion=0,
                    latency_ms=1400,
                    ttft_ms=None,
                ),
            ],
            wall_ms=1650,
            rerank_ms=None,  # already in calls
        )
        for sid, rec, mrr, rare in (
            ("168", 0.62, 0.88, True),
            ("4456", 0.85, 1.0, True),
            ("445", 0.75, 0.95, False),
            ("2791", 0.72, 0.92, False),
        )
    ]

    def variant(
        variant_id: str,
        records: list[SampleRecord],
        metrics: dict[str, float | None],
    ) -> VariantResult:
        return VariantResult(
            variant_id=variant_id,
            sample_size=len(records),
            metrics=metrics,
            manifest=manifest(
                lesson_id="rag-hybrid-rerank",
                variant_id=variant_id,
                roles={
                    "generator": "chat-small",
                    "embedder": "embed",
                    "reranker": "rerank",
                    "judge": "judge",
                },
                upstreams={
                    "chat-small": "deepseek-v4.1-flash",
                    "embed": "qwen3-embedding-8b",
                    "rerank": "BAAI/bge-reranker-base",
                    "judge": "gpt-6-luna",
                },
                dataset_revision="8a845907dc1cff31d42fa6f7bb9c6eef5f3ae6f6",
                sample_seed=20261130,
                sample_ids=[r.sample_id for r in records],
            ),
            records=records,
        )

    variants = {
        "vector_only": variant(
            "vector_only",
            vector_records,
            {
                "recall_at_10": 0.3875,
                "mrr": 0.4375,
                "faithfulness": 0.8875,
                "answer_correctness": 0.475,
                "retrieval_p50_ms": 255.0,
                "latency_p50_ms": 1100.0,
                "cost_per_1k_usd": 0.42,
            },
        ),
        "bm25_only": variant(
            "bm25_only",
            bm25_records,
            {
                "recall_at_10": 0.5875,
                "mrr": 0.6625,
                "faithfulness": None,
                "answer_correctness": None,
                "retrieval_p50_ms": 7.0,
                "latency_p50_ms": None,
                "cost_per_1k_usd": None,
            },
        ),
        "hybrid_rrf": variant(
            "hybrid_rrf",
            hybrid_records,
            {
                "recall_at_10": 0.725,
                "mrr": 0.7625,
                "faithfulness": None,
                "answer_correctness": None,
                "retrieval_p50_ms": 290.0,
                "latency_p50_ms": None,
                "cost_per_1k_usd": None,
            },
        ),
        # Mirrors the live BioASQ finding: fusion wins; rerank adds latency without MRR/AC gains.
        "hybrid_rerank": variant(
            "hybrid_rerank",
            rerank_records,
            {
                "recall_at_10": 0.70,
                "mrr": 0.70,
                "faithfulness": 0.9,
                "answer_correctness": 0.45,
                "retrieval_p50_ms": 900.0,
                "latency_p50_ms": 1800.0,
                "cost_per_1k_usd": 0.48,
            },
        ),
        "rerank_depth_100": variant(
            "rerank_depth_100",
            depth_records,
            {
                "recall_at_10": 0.69,
                "mrr": 0.68,
                "faithfulness": None,
                "answer_correctness": None,
                "retrieval_p50_ms": 1600.0,
                "latency_p50_ms": None,
                "cost_per_1k_usd": None,
            },
        ),
    }
    return LessonResults(
        lesson_id="rag-hybrid-rerank",
        variants=variants,
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="embedder", name="qwen3-embedding-8b"),
                ModelRef(role="generator", name="deepseek-v4.1-flash"),
                ModelRef(role="judge", name="gpt-6-luna"),
                ModelRef(role="reranker", name="BAAI/bge-reranker-base"),
            ],
            datasets=[
                DatasetRef(
                    name="BioASQ Task 11b (rag-mini-bioasq subset)",
                    url="https://huggingface.co/datasets/enelpol/rag-mini-bioasq",
                    license="CC-BY-2.5",
                    revision="8a845907dc1cff31d42fa6f7bb9c6eef5f3ae6f6",
                    subset="test questions; corpus = the abstracts relevant to any test question",
                    sample_size=4,
                )
            ],
            notes="Synthetic fixture for unit tests.",
        ),
        metrics=METRIC_DEFS,
    )
