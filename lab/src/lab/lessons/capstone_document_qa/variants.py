"""Five measured pipelines for the eight narrative steps."""

from __future__ import annotations

from collections.abc import Sequence

from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.pipeline import answer_cited, answer_free_text, retrieve
from lab.lessons.capstone_document_qa.prepare import CapstoneResources
from lab.lessons.capstone_document_qa.prompts import PROMPT_VERSION
from lab.lessons.capstone_document_qa.scoring import QaOutput

QUESTION_TOKENS = 40
GENERATION = CallEstimate(2_450, 130)
JUDGE_CALLS = (
    CallEstimate(1_100, 180, role="judge"),
    CallEstimate(1_100, 180, role="judge"),
    CallEstimate(1_150, 200, role="judge"),
    CallEstimate(1_150, 190, role="judge"),
)
EMBED_QUERY = CallEstimate(QUESTION_TOKENS, 0, role="embedder")
RERANK = CallEstimate(2_000, 0, role="reranker")

COMMON = {
    "prompt_version": PROMPT_VERSION,
    "max_tokens": 300,
    "temperature": 0,
}


def _free_estimate(_: PaperQuestion) -> Sequence[CallEstimate]:
    return [EMBED_QUERY, GENERATION, *JUDGE_CALLS]


def _hybrid_estimate(_: PaperQuestion) -> Sequence[CallEstimate]:
    return [EMBED_QUERY, RERANK, GENERATION, *JUDGE_CALLS]


def _guarded_estimate(_: PaperQuestion) -> Sequence[CallEstimate]:
    # Gate may skip generation; estimate assumes one generation + possible retry on a fraction.
    return [EMBED_QUERY, RERANK, GENERATION, *JUDGE_CALLS]


async def naive_rag(sample: PaperQuestion, ctx: RunContext, res: CapstoneResources) -> QaOutput:
    chunks, rerank_max = await retrieve(sample, ctx, res, family="fixed", mode="vector")
    return await answer_free_text(sample, ctx, res, chunks, rerank_max=rerank_max)


async def hybrid_rerank(sample: PaperQuestion, ctx: RunContext, res: CapstoneResources) -> QaOutput:
    chunks, rerank_max = await retrieve(sample, ctx, res, family="section", mode="hybrid")
    return await answer_free_text(sample, ctx, res, chunks, rerank_max=rerank_max)


async def cited_answers(sample: PaperQuestion, ctx: RunContext, res: CapstoneResources) -> QaOutput:
    chunks, rerank_max = await retrieve(sample, ctx, res, family="section", mode="hybrid")
    return await answer_cited(sample, ctx, res, chunks, rerank_max=rerank_max, retry_on_error=False)


async def guarded(sample: PaperQuestion, ctx: RunContext, res: CapstoneResources) -> QaOutput:
    chunks, rerank_max = await retrieve(sample, ctx, res, family="section", mode="hybrid")
    return await answer_cited(
        sample,
        ctx,
        res,
        chunks,
        rerank_max=rerank_max,
        tau=res.facts.tau,
        retry_on_error=True,
    )


async def strict_gate(sample: PaperQuestion, ctx: RunContext, res: CapstoneResources) -> QaOutput:
    chunks, rerank_max = await retrieve(sample, ctx, res, family="section", mode="hybrid")
    return await answer_cited(
        sample,
        ctx,
        res,
        chunks,
        rerank_max=rerank_max,
        tau=res.facts.tau_strict,
        retry_on_error=True,
    )


type CapstoneVariant = FnVariant[PaperQuestion, QaOutput, CapstoneResources]

VARIANTS: list[CapstoneVariant] = [
    FnVariant(
        id="naive_rag",
        version="1",
        output_type=QaOutput,
        fn=naive_rag,
        params={**COMMON, "retrieval": "vector", "family": "fixed"},
        expected_calls=6,
        estimate_fn=_free_estimate,
    ),
    FnVariant(
        id="hybrid_rerank",
        version="1",
        output_type=QaOutput,
        fn=hybrid_rerank,
        params={**COMMON, "retrieval": "hybrid+rerank", "family": "section"},
        expected_calls=7,
        estimate_fn=_hybrid_estimate,
    ),
    FnVariant(
        id="cited_answers",
        version="1",
        output_type=QaOutput,
        fn=cited_answers,
        params={**COMMON, "retrieval": "hybrid+rerank", "answer": "cited"},
        expected_calls=7,
        estimate_fn=_hybrid_estimate,
    ),
    FnVariant(
        id="guarded",
        version="1",
        output_type=QaOutput,
        fn=guarded,
        params={**COMMON, "retrieval": "hybrid+rerank", "answer": "cited", "gate": "tau"},
        expected_calls=8,
        estimate_fn=_guarded_estimate,
    ),
    FnVariant(
        id="strict_gate",
        version="1",
        output_type=QaOutput,
        fn=strict_gate,
        params={**COMMON, "retrieval": "hybrid+rerank", "answer": "cited", "gate": "tau_strict"},
        expected_calls=8,
        estimate_fn=_guarded_estimate,
    ),
]
