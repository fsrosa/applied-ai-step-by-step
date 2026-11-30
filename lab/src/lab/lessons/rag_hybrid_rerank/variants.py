"""The five measured pipelines. Retrieval runs inside `ctx.stage("retrieval")`; the Ragas judge
runs last, inside `ctx.unmeasured()`, so evaluation never enters latency or cost chips."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.rag_hybrid_rerank.dataset import BioAsqSample, Passage
from lab.lessons.rag_hybrid_rerank.fusion import rrf
from lab.lessons.rag_hybrid_rerank.judge import judge
from lab.lessons.rag_hybrid_rerank.prepare import BM25_B, BM25_K1, RagResources
from lab.lessons.rag_hybrid_rerank.prompts import PROMPT_VERSION, render_messages
from lab.lessons.rag_hybrid_rerank.scoring import K, RagOutput
from lab.lessons.rag_hybrid_rerank.text import TOKENIZER_VERSION, rare_terms

K_CONTEXT = 5
LEG_DEPTH = 50
RRF_K = 60
RERANK_DEPTH = 30
DEEP_RERANK_DEPTH = 100
MAX_TOKENS = 300
TOP_TEXT_CHARS = 200

# Token estimates per call (tiktoken on the probe prompts; replaced by measured usage).
QUESTION_TOKENS = 25
GENERATION = CallEstimate(2_525, 120)
JUDGE_CALLS = (
    CallEstimate(900, 150, role="judge"),  # faithfulness: statements
    CallEstimate(3_250, 400, role="judge"),  # faithfulness: NLI over the 5 abstracts
    CallEstimate(1_100, 180, role="judge"),  # factual correctness: answer claims
    CallEstimate(1_100, 180, role="judge"),  # factual correctness: claims vs reference
    CallEstimate(1_150, 200, role="judge"),  # factual correctness: reference claims
    CallEstimate(1_150, 190, role="judge"),  # factual correctness: claims vs answer
)
EMBED_QUERY = CallEstimate(QUESTION_TOKENS, 0, role="embedder")

COMMON = {
    "k_retrieve": K,
    "bm25": {"k1": BM25_K1, "b": BM25_B, "tokenizer_version": TOKENIZER_VERSION},
}
ANSWERING = {"k_context": K_CONTEXT, "prompt_version": PROMPT_VERSION, "max_tokens": MAX_TOKENS}


async def vector_search(
    sample: BioAsqSample, ctx: RunContext, res: RagResources, k: int
) -> list[int]:
    [vector] = (await ctx.embedder.embed([sample.question])).vectors
    return [int(hit.id) for hit in await res.vectors.search(vector, k)]


async def bm25_search(sample: BioAsqSample, res: RagResources, k: int) -> list[int]:
    return await asyncio.to_thread(res.bm25.search, sample.question, k)


async def hybrid_candidates(
    sample: BioAsqSample, ctx: RunContext, res: RagResources, top_n: int
) -> list[int]:
    depth = max(LEG_DEPTH, top_n)
    vector_ids, bm25_ids = await asyncio.gather(
        vector_search(sample, ctx, res, depth), bm25_search(sample, res, depth)
    )
    fused = rrf([[str(i) for i in vector_ids], [str(i) for i in bm25_ids]], k=RRF_K, top_n=top_n)
    return [int(doc_id) for doc_id, _ in fused]


async def rerank(
    sample: BioAsqSample, candidates: Sequence[int], ctx: RunContext, res: RagResources
) -> list[int]:
    if ctx.reranker is None:
        raise RuntimeError("rag-hybrid-rerank needs the 'reranker' role")
    texts = [res.passages[pmid].text for pmid in candidates]
    result = await ctx.reranker.rerank(sample.question, texts, top_n=K)
    return [candidates[item.index] for item in result.items]


def _output(sample: BioAsqSample, res: RagResources, retrieved: list[int]) -> RagOutput:
    top = res.passages[retrieved[0]].text[:TOP_TEXT_CHARS] if retrieved else ""
    return RagOutput(
        question=sample.question,
        retrieved=retrieved,
        top_text=top,
        rare_terms=rare_terms(sample.question, res.df),
        corpus_size=res.corpus_size,
    )


async def answer_and_judge(
    sample: BioAsqSample, ctx: RunContext, res: RagResources, out: RagOutput
) -> RagOutput:
    context: list[Passage] = [res.passages[pmid] for pmid in out.retrieved[:K_CONTEXT]]
    result = await ctx.chat(
        "generator", render_messages(sample.question, context), max_tokens=MAX_TOKENS
    )
    answer = (result.content or "").strip()
    async with ctx.unmeasured():
        scores = await judge(
            sample.question, answer, [p.text for p in context], sample.reference_answer, ctx
        )
    return out.model_copy(
        update={"context_ids": [p.pmid for p in context], "answer": answer, "eval": scores}
    )


async def vector_only(sample: BioAsqSample, ctx: RunContext, res: RagResources) -> RagOutput:
    async with ctx.stage("retrieval"):
        retrieved = await vector_search(sample, ctx, res, K)
    return await answer_and_judge(sample, ctx, res, _output(sample, res, retrieved))


async def bm25_only(sample: BioAsqSample, ctx: RunContext, res: RagResources) -> RagOutput:
    async with ctx.stage("retrieval"):
        retrieved = await bm25_search(sample, res, K)
    return _output(sample, res, retrieved)


async def hybrid_rrf(sample: BioAsqSample, ctx: RunContext, res: RagResources) -> RagOutput:
    async with ctx.stage("retrieval"):
        retrieved = await hybrid_candidates(sample, ctx, res, K)
    return _output(sample, res, retrieved)


async def hybrid_rerank(sample: BioAsqSample, ctx: RunContext, res: RagResources) -> RagOutput:
    async with ctx.stage("retrieval"):
        candidates = await hybrid_candidates(sample, ctx, res, RERANK_DEPTH)
        retrieved = await rerank(sample, candidates, ctx, res)
    return await answer_and_judge(sample, ctx, res, _output(sample, res, retrieved))


async def rerank_depth_100(sample: BioAsqSample, ctx: RunContext, res: RagResources) -> RagOutput:
    async with ctx.stage("retrieval"):
        candidates = await hybrid_candidates(sample, ctx, res, DEEP_RERANK_DEPTH)
        retrieved = await rerank(sample, candidates, ctx, res)
    return _output(sample, res, retrieved)


def _answering_estimate(_: BioAsqSample) -> Sequence[CallEstimate]:
    return [EMBED_QUERY, GENERATION, *JUDGE_CALLS]


def _embed_estimate(_: BioAsqSample) -> Sequence[CallEstimate]:
    return [EMBED_QUERY]


type RagVariant = FnVariant[BioAsqSample, RagOutput, RagResources]

VARIANTS: list[RagVariant] = [
    FnVariant(
        id="vector_only",
        version="1",
        output_type=RagOutput,
        fn=vector_only,
        params={**COMMON, **ANSWERING, "retrieval": "vector"},
        expected_calls=8,
        estimate_fn=_answering_estimate,
    ),
    FnVariant(
        id="bm25_only",
        version="1",
        output_type=RagOutput,
        fn=bm25_only,
        params={**COMMON, "retrieval": "bm25"},
        expected_calls=0,
        estimate_fn=lambda _: [],
    ),
    FnVariant(
        id="hybrid_rrf",
        version="1",
        output_type=RagOutput,
        fn=hybrid_rrf,
        params={**COMMON, "retrieval": "hybrid", "leg_depth": LEG_DEPTH, "rrf_k": RRF_K},
        expected_calls=1,
        estimate_fn=_embed_estimate,
    ),
    FnVariant(
        id="hybrid_rerank",
        version="1",
        output_type=RagOutput,
        fn=hybrid_rerank,
        params={
            **COMMON,
            **ANSWERING,
            "retrieval": "hybrid+rerank",
            "leg_depth": LEG_DEPTH,
            "rrf_k": RRF_K,
            "candidates": RERANK_DEPTH,
        },
        expected_calls=9,
        estimate_fn=_answering_estimate,
    ),
    FnVariant(
        id="rerank_depth_100",
        version="1",
        output_type=RagOutput,
        fn=rerank_depth_100,
        params={
            **COMMON,
            "retrieval": "hybrid+rerank",
            "leg_depth": DEEP_RERANK_DEPTH,
            "rrf_k": RRF_K,
            "candidates": DEEP_RERANK_DEPTH,
        },
        expected_calls=2,
        estimate_fn=_embed_estimate,
    ),
]
