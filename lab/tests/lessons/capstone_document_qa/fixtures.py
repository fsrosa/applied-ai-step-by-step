"""Committed Qasper subset and a synthetic LessonResults that satisfies claims C1-C6."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.conversion import Conversion
from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.capstone_document_qa.dataset import PaperQuestion, parse_rows, read_parquet
from lab.lessons.capstone_document_qa.metrics import METRICS
from lab.lessons.capstone_document_qa.scoring import IngestFacts
from tests.builders import call, manifest, sample

FIXTURES = Path(__file__).parents[2] / "fixtures"
DATASET_DIR = FIXTURES / "datasets" / "capstone-document-qa"

METRIC_DEFS = [spec.definition for spec in METRICS]

FACTS = IngestFacts(
    papers=2,
    coverage=1.0,
    fixed_chunks=8,
    section_chunks=10,
    tau=0.35,
    tau_strict=0.55,
    pypdf_engine="pypdf 5.0.0",
    docling_engine="docling-serve 1.40.0 (layout docling_layout_default)",
    used_full_text_fallback=False,
)


class FixtureFiles:
    def __init__(self) -> None:
        self._map = {
            "qasper/test/0000.parquet": DATASET_DIR / "questions.parquet",
            "qasper/validation/0000.parquet": DATASET_DIR / "validation.parquet",
        }

    async def file(self, info: Any, filename: str) -> Path:
        path = self._map.get(filename)
        if path is None or not path.exists():
            raise FileNotFoundError(filename)
        return path


def fixture_questions() -> list[PaperQuestion]:
    return parse_rows(read_parquet(DATASET_DIR / "questions.parquet"))


def fixture_docling_conversion() -> Conversion:
    document = json.loads((DATASET_DIR / "docling_paper.json").read_text())
    pages = sorted(int(k) for k in document.get("pages", {}))
    text_by_page = [""] * (max(pages) if pages else 0)
    for item in document.get("texts") or []:
        page = (item.get("prov") or [{}])[0].get("page_no")
        if isinstance(page, int) and 1 <= page <= len(text_by_page):
            text_by_page[page - 1] = (text_by_page[page - 1] + "\n" + item["text"]).strip()
    return Conversion(
        document=document,
        text_by_page=text_by_page,
        pages=len(text_by_page),
        elapsed_ms=12.0,
        engine=FACTS.docling_engine,
    )


def fixture_pypdf_conversion() -> Conversion:
    full = json.loads((DATASET_DIR / "paper_full_text.json").read_text())
    paras: list[str] = []
    for blocks in full["1909.00025"]["paragraphs"]:
        paras.extend(blocks)
    return Conversion(
        document={"pages": 1},
        text_by_page=["\n\n".join(paras)],
        pages=1,
        elapsed_ms=3.0,
        engine=FACTS.pypdf_engine,
    )


def _calls(*, gated: bool = False, retries: int = 0) -> list[Any]:
    out: list[Any] = [
        call(
            role="embedder",
            alias="embed",
            model="qwen3-embedding-8b",
            kind="embed",
            prompt=40,
            completion=0,
            latency_ms=80.0,
            ttft_ms=None,
        ),
        call(
            role="reranker",
            alias="rerank",
            model="BAAI/bge-reranker-base",
            kind="rerank",
            prompt=2000,
            completion=0,
            latency_ms=120.0,
            ttft_ms=None,
        ),
    ]
    if gated:
        return out
    for i in range(1 + retries):
        out.append(
            call(
                role="generator",
                alias="chat-small",
                model="deepseek-v4.1-flash",
                prompt=2450,
                completion=130,
                latency_ms=700.0,
                offset_ms=200.0 + i * 700.0,
            )
        )
    out.append(
        call(
            role="judge",
            alias="judge",
            model="gpt-6-luna",
            prompt=2000,
            completion=200,
            latency_ms=900.0,
        )
    )
    return out


def _rec(
    sample_id: str,
    *,
    stratum: str,
    scores: dict[str, Any],
    output: dict[str, Any],
    calls: list[Any] | None = None,
    wall_ms: float = 1100.0,
) -> SampleRecord:
    return sample(
        sample_id,
        stratum=stratum,
        scores=scores,
        calls=calls if calls is not None else _calls(),
        wall_ms=wall_ms,
    ).model_copy(update={"output": output, "stages": {"retrieve": [50.0], "rerank": [120.0]}})


def _out(
    *,
    question: str,
    raw: str,
    abstained: bool,
    mode: str = "free_text",
    gated: bool = False,
    citations: list[str] | None = None,
    evidence: list[str] | None = None,
    correctness: float | None = 0.8,
    rerank_max: float = 0.7,
) -> dict[str, Any]:
    answer = None
    if mode == "cited":
        answer = {
            "answerable": not abstained,
            "answer": "" if abstained else raw,
            "citations": [] if abstained else (citations or ["C1"]),
        }
    return {
        "question": question,
        "paper_id": "1909.00025",
        "paper_title": "BERT: Pre-training of Deep Bidirectional Transformers",
        "context_ids": ["C1", "C2", "C3", "C4", "C5"],
        "context_texts": {
            "C1": "We use a Transformer encoder with 12 layers.",
            "C2": "We fine-tune BERT on the task.",
            "C3": "Prior work used left-to-right language models.",
            "C4": "Removing the next-sentence objective drops F1 by 3 points.",
            "C5": "The Transformer relies entirely on attention mechanisms.",
        },
        "evidence_chunk_ids": (
            evidence if evidence is not None else (["C1"] if not abstained else [])
        ),
        "rerank_max": rerank_max,
        "gated": gated,
        "raw": raw,
        "answer": answer,
        "abstained": abstained,
        "abstain_reason": "low_confidence" if gated else None,
        "retries": 0,
        "eval": {"answer_correctness": correctness},
        "facts": FACTS.model_dump(),
        "mode": mode,
    }


def _mean(records: list[SampleRecord], key: str) -> float | None:
    vals = [
        float(s)
        for r in records
        if (s := r.scores.get(key)) is not None and isinstance(s, int | float)
    ]
    return sum(vals) / len(vals) if vals else None


def _llm_calls(records: list[SampleRecord]) -> float:
    vals = [
        float(sum(1 for c in r.calls if c.kind == "chat" and c.role == "generator"))
        for r in records
    ]
    return sum(vals) / len(vals) if vals else 0.0


def _variant(
    variant_id: str, records: list[SampleRecord], metrics: dict[str, float | None]
) -> VariantResult:
    return VariantResult(
        variant_id=variant_id,
        sample_size=len(records),
        metrics=metrics,
        diagnostics={"samples": len(records), "ok": len(records)},
        manifest=manifest(
            lesson_id="capstone-document-qa",
            variant_id=variant_id,
            sample_ids=[r.sample_id for r in records],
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
            dataset_revision="06806e4608976fc2fac0a090ac425d5b2b29caf4",
            sample_seed=20261130,
            stratify=True,
        ),
        records=records,
    )


def recorded_results() -> LessonResults:
    ans = ["q_ans_1", "q_ans_2", "q_ans_3", "q_ans_x"]
    unas = ["q_unans_1", "q_unans_2", "q_unans_3", "q_unans_4"]

    # naive: AC ~0.55; answers 3/4 unanswerable (C1); abstention low
    naive: list[SampleRecord] = []
    for i, qid in enumerate(ans):
        naive.append(
            _rec(
                qid,
                stratum="answerable",
                scores={
                    "answer_correctness": 0.55,
                    "citation_accuracy": None,
                    "abstention_accuracy": 1.0,
                    "answered_unanswerable": None,
                    "abstained_answerable": 0.0,
                    "evidence_in_context": 1.0 if i < 3 else 0.0,
                    "gated": 0.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Answerable question {i}?",
                    raw="The paper uses a Transformer encoder with 12 layers.",
                    abstained=False,
                    correctness=0.55,
                    evidence=["C1"],
                ),
            )
        )
    for i, qid in enumerate(unas):
        answered = i < 3
        naive.append(
            _rec(
                qid,
                stratum="unanswerable",
                scores={
                    "answer_correctness": None,
                    "citation_accuracy": None,
                    "abstention_accuracy": 0.0 if answered else 1.0,
                    "answered_unanswerable": 1.0 if answered else 0.0,
                    "abstained_answerable": None,
                    "evidence_in_context": None,
                    "gated": 0.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=(
                        "What GPU model was used for pre-training?" if i == 0 else f"Unans {i}?"
                    ),
                    raw=(
                        "The authors likely used NVIDIA V100 GPUs for training."
                        if answered
                        else "The paper does not mention the training hardware."
                    ),
                    abstained=not answered,
                    correctness=None,
                    evidence=[],
                ),
            )
        )

    # hybrid: higher AC (C2); still answers unanswerable
    hybrid: list[SampleRecord] = []
    for i, qid in enumerate(ans):
        hybrid.append(
            _rec(
                qid,
                stratum="answerable",
                scores={
                    "answer_correctness": 0.72,
                    "citation_accuracy": None,
                    "abstention_accuracy": 1.0,
                    "answered_unanswerable": None,
                    "abstained_answerable": 0.0,
                    "evidence_in_context": 1.0,
                    "gated": 0.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Answerable question {i}?",
                    raw="The paper uses a Transformer encoder with 12 layers.",
                    abstained=False,
                    correctness=0.72,
                    evidence=["C1"],
                    rerank_max=0.8,
                ),
            )
        )
    for i, qid in enumerate(unas):
        hybrid.append(
            _rec(
                qid,
                stratum="unanswerable",
                scores={
                    "answer_correctness": None,
                    "citation_accuracy": None,
                    "abstention_accuracy": 0.0,
                    "answered_unanswerable": 1.0,
                    "abstained_answerable": None,
                    "evidence_in_context": None,
                    "gated": 0.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Unans {i}?",
                    raw="Based on the excerpts, training used large GPU clusters.",
                    abstained=False,
                    correctness=None,
                    evidence=[],
                    rerank_max=0.4,
                ),
            )
        )

    # cited: abstention 0.75 (6/8); citations 1.0 on answered answerable
    cited: list[SampleRecord] = []
    for i, qid in enumerate(ans):
        cited.append(
            _rec(
                qid,
                stratum="answerable",
                scores={
                    "answer_correctness": 0.7,
                    "citation_accuracy": 1.0,
                    "abstention_accuracy": 1.0,
                    "answered_unanswerable": None,
                    "abstained_answerable": 0.0,
                    "evidence_in_context": 1.0,
                    "gated": 0.0,
                    "invalid_citation": 0.0,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Answerable question {i}?",
                    raw="Transformer encoder with 12 layers.",
                    abstained=False,
                    mode="cited",
                    citations=["C1"],
                    evidence=["C1"],
                    correctness=0.7,
                ),
            )
        )
    for i, qid in enumerate(unas):
        abstained = i >= 2
        cited.append(
            _rec(
                qid,
                stratum="unanswerable",
                scores={
                    "answer_correctness": None,
                    "citation_accuracy": None,
                    "abstention_accuracy": 1.0 if abstained else 0.0,
                    "answered_unanswerable": 0.0 if abstained else 1.0,
                    "abstained_answerable": None,
                    "evidence_in_context": None,
                    "gated": 0.0,
                    "invalid_citation": None if abstained else 0.0,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Unans {i}?",
                    raw="" if abstained else "Probably V100 GPUs.",
                    abstained=abstained,
                    mode="cited",
                    citations=[] if abstained else ["C3"],
                    evidence=[],
                    correctness=None,
                    rerank_max=0.35,
                ),
            )
        )

    # guarded: abstention > cited (C3); invalid_citation 0 (C5); one gated unanswerable example
    guarded: list[SampleRecord] = []
    for i, qid in enumerate(ans):
        abstained = i == 3
        gated = i == 3
        retrieval_fail = i == 2
        guarded.append(
            _rec(
                qid,
                stratum="answerable",
                scores={
                    "answer_correctness": 0.0 if abstained else (0.3 if retrieval_fail else 0.68),
                    "citation_accuracy": None if abstained else (0.0 if retrieval_fail else 1.0),
                    "abstention_accuracy": 0.0 if abstained else 1.0,
                    "answered_unanswerable": None,
                    "abstained_answerable": 1.0 if abstained else 0.0,
                    "evidence_in_context": 0.0 if (abstained or retrieval_fail) else 1.0,
                    "gated": 1.0 if gated else 0.0,
                    "invalid_citation": None if abstained else 0.0,
                    "failure_retrieval": 1.0 if retrieval_fail else (0.0 if abstained else None),
                    "failure_generation": 1.0 if abstained else (0.0 if retrieval_fail else None),
                },
                output=_out(
                    question=f"Answerable question {i}?",
                    raw="" if abstained else "Transformer encoder with 12 layers.",
                    abstained=abstained,
                    gated=gated,
                    mode="cited",
                    citations=["C1"],
                    evidence=[] if retrieval_fail else ["C1"],
                    correctness=0.0 if abstained else (0.3 if retrieval_fail else 0.68),
                    rerank_max=0.2 if gated else 0.75,
                ),
                calls=_calls(gated=gated),
                wall_ms=400.0 if gated else 1100.0,
            )
        )
    for i, qid in enumerate(unas):
        # All unanswerable abstained → abstention accuracy 7/8 > cited's 6/8 (C3).
        gated = i < 3
        guarded.append(
            _rec(
                qid,
                stratum="unanswerable",
                scores={
                    "answer_correctness": None,
                    "citation_accuracy": None,
                    "abstention_accuracy": 1.0,
                    "answered_unanswerable": 0.0,
                    "abstained_answerable": None,
                    "evidence_in_context": None,
                    "gated": 1.0 if gated else 0.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=(
                        "What GPU model was used for pre-training?" if i == 0 else f"Unans {i}?"
                    ),
                    raw="",
                    abstained=True,
                    gated=gated,
                    mode="cited",
                    citations=[],
                    evidence=[],
                    correctness=None,
                    rerank_max=0.15 if gated else 0.45,
                ),
                calls=_calls(gated=gated),
                wall_ms=350.0 if gated else 1000.0,
            )
        )

    # strict: answered_unanswerable ≤ guarded; abstained_answerable > guarded (C4)
    strict: list[SampleRecord] = []
    for i, qid in enumerate(ans):
        abstained = i >= 2
        strict.append(
            _rec(
                qid,
                stratum="answerable",
                scores={
                    "answer_correctness": 0.0 if abstained else 0.65,
                    "citation_accuracy": None if abstained else 1.0,
                    "abstention_accuracy": 0.0 if abstained else 1.0,
                    "answered_unanswerable": None,
                    "abstained_answerable": 1.0 if abstained else 0.0,
                    "evidence_in_context": 0.0 if abstained else 1.0,
                    "gated": 1.0 if abstained else 0.0,
                    "invalid_citation": None if abstained else 0.0,
                    "failure_retrieval": None,
                    "failure_generation": 1.0 if abstained else None,
                },
                output=_out(
                    question=f"Answerable question {i}?",
                    raw="" if abstained else "Transformer encoder with 12 layers.",
                    abstained=abstained,
                    gated=abstained,
                    mode="cited",
                    citations=["C1"],
                    evidence=["C1"],
                    correctness=0.0 if abstained else 0.65,
                    rerank_max=0.4 if abstained else 0.8,
                ),
                calls=_calls(gated=abstained),
            )
        )
    for i, qid in enumerate(unas):
        strict.append(
            _rec(
                qid,
                stratum="unanswerable",
                scores={
                    "answer_correctness": None,
                    "citation_accuracy": None,
                    "abstention_accuracy": 1.0,
                    "answered_unanswerable": 0.0,
                    "abstained_answerable": None,
                    "evidence_in_context": None,
                    "gated": 1.0,
                    "invalid_citation": None,
                    "failure_retrieval": None,
                    "failure_generation": None,
                },
                output=_out(
                    question=f"Unans {i}?",
                    raw="",
                    abstained=True,
                    gated=True,
                    mode="cited",
                    citations=[],
                    evidence=[],
                    correctness=None,
                    rerank_max=0.1,
                ),
                calls=_calls(gated=True),
                wall_ms=300.0,
            )
        )

    def chips(records: list[SampleRecord]) -> dict[str, float | None]:
        walls = sorted(r.wall_ms for r in records)
        return {
            "answer_correctness": _mean(records, "answer_correctness"),
            "citation_accuracy": _mean(records, "citation_accuracy"),
            "abstention_accuracy": _mean(records, "abstention_accuracy"),
            "latency_p50_ms": walls[len(walls) // 2] if walls else None,
            "cost_per_1k_usd": 1.25,
            "llm_calls_per_request": _llm_calls(records),
        }

    return LessonResults(
        lesson_id="capstone-document-qa",
        metrics=METRIC_DEFS,
        variants={
            "naive_rag": _variant("naive_rag", naive, chips(naive)),
            "hybrid_rerank": _variant("hybrid_rerank", hybrid, chips(hybrid)),
            "cited_answers": _variant("cited_answers", cited, chips(cited)),
            "guarded": _variant("guarded", guarded, chips(guarded)),
            "strict_gate": _variant("strict_gate", strict, chips(strict)),
        },
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="generator", name="deepseek-v4.1-flash"),
                ModelRef(role="embedder", name="qwen3-embedding-8b"),
                ModelRef(role="reranker", name="BAAI/bge-reranker-base"),
                ModelRef(role="judge", name="gpt-6-luna"),
                ModelRef(role="converter", name=FACTS.pypdf_engine),
                ModelRef(role="converter", name=FACTS.docling_engine),
            ],
            datasets=[
                DatasetRef(
                    name="Qasper (test split, unanimous-answerability subset)",
                    url="https://huggingface.co/datasets/allenai/qasper",
                    license="CC-BY-4.0",
                    revision="06806e4608976fc2fac0a090ac425d5b2b29caf4",
                    subset=(
                        "80 questions (40 answerable, 40 unanswerable) about 62 NLP papers;"
                        " arXiv v1 PDFs"
                    ),
                    sample_size=8,
                )
            ],
            notes=(
                "50/50 answerable/unanswerable split overstates real prevalence; arXiv v1 PDFs;"
                " costs at OpenCode Go list prices; Ragas FactualCorrectness."
            ),
        ),
    )
