"""Retrieve → (gate) → generate → (validate) with `ctx.stage` spans."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence

from lab.lesson_api import RunContext
from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.guardrails import (
    CITATION_IDS,
    CitedAnswer,
    gate,
    validate_citations,
)
from lab.lessons.capstone_document_qa.judge import judge as judge_answer
from lab.lessons.capstone_document_qa.prepare import (
    LEG_DEPTH,
    RRF_K,
    CapstoneResources,
    ChunkRec,
)
from lab.lessons.capstone_document_qa.prompts import (
    CITED_ANSWER_FORMAT,
    cited_messages,
    free_text_messages,
)
from lab.lessons.capstone_document_qa.scoring import QaOutput
from lab.retrieval.fusion import rrf

K_CONTEXT = 5
MAX_TOKENS = 300
TEMPERATURE = 0.0


async def retrieve(
    question: PaperQuestion,
    ctx: RunContext,
    res: CapstoneResources,
    *,
    family: str,
    mode: str,
) -> tuple[list[ChunkRec], float | None]:
    """Return top context chunks and max rerank score (None when no rerank)."""
    paper_id = question.paper_id
    where = {"paper_id": paper_id, "family": family}

    async with ctx.stage("retrieve"):
        [qv] = (await ctx.embedder.embed([question.question])).vectors
        if mode == "vector":
            hits = await res.vectors.search(qv, K_CONTEXT, where=where)
            chunks = [res.chunks[h.id] for h in hits if h.id in res.chunks]
            return chunks, None

        vector_hits, bm25_hits = await asyncio.gather(
            res.vectors.search(qv, LEG_DEPTH, where=where),
            asyncio.to_thread(
                lambda: (
                    res.bm25_by_paper[paper_id].search(question.question, LEG_DEPTH)
                    if paper_id in res.bm25_by_paper
                    else []
                )
            ),
        )
        fused = rrf(
            [[h.id for h in vector_hits], [h.id for h in bm25_hits]],
            k=RRF_K,
            top=LEG_DEPTH,
        )
        candidates = [res.chunks[doc_id] for doc_id, _ in fused if doc_id in res.chunks]

    async with ctx.stage("rerank"):
        if ctx.reranker is None or not candidates:
            return candidates[:K_CONTEXT], None
        result = await ctx.reranker.rerank(
            question.question, [c.text for c in candidates], top_n=K_CONTEXT
        )
        ranked = [candidates[item.index] for item in result.items if item.index < len(candidates)]
        rerank_max = max((item.score for item in result.items), default=None)
        return ranked, rerank_max


def _label_chunks(chunks: Sequence[ChunkRec]) -> list[tuple[str, str]]:
    return [(CITATION_IDS[i], c.text) for i, c in enumerate(chunks[:K_CONTEXT])]


def _base_output(
    sample: PaperQuestion,
    chunks: Sequence[ChunkRec],
    res: CapstoneResources,
    *,
    rerank_max: float | None,
    mode: str,
) -> QaOutput:
    labeled = _label_chunks(chunks)
    context_ids = [lab for lab, _ in labeled]
    # Map C-labels back to chunk ids for evidence scoring.
    chunk_ids = [c.id for c in chunks[:K_CONTEXT]]
    evidence = res.evidence_map.get(sample.id, frozenset())
    # Evidence map uses chunk ids; rewrite to C-labels that overlap.
    evidence_labels = [
        lab for lab, cid in zip(context_ids, chunk_ids, strict=False) if cid in evidence
    ]
    paper = res.papers.get(sample.paper_id)
    return QaOutput(
        question=sample.question,
        paper_id=sample.paper_id,
        paper_title=paper.title if paper else sample.title,
        context_ids=context_ids,
        context_texts={lab: text for lab, text in labeled},
        evidence_chunk_ids=evidence_labels,
        rerank_max=rerank_max,
        facts=res.facts,
        mode=mode,  # type: ignore[arg-type]
    )


async def answer_free_text(
    sample: PaperQuestion,
    ctx: RunContext,
    res: CapstoneResources,
    chunks: Sequence[ChunkRec],
    *,
    rerank_max: float | None,
) -> QaOutput:
    out = _base_output(sample, chunks, res, rerank_max=rerank_max, mode="free_text")
    async with ctx.stage("generate"):
        result = await ctx.chat(
            "generator",
            free_text_messages(sample.question, [c.text for c in chunks[:K_CONTEXT]]),
            max_tokens=MAX_TOKENS,
            temperature=TEMPERATURE,
        )
    raw = (result.content or "").strip()
    out = out.model_copy(update={"raw": raw})
    if sample.stratum == "answerable" and sample.reference_answer:
        async with ctx.unmeasured():
            scores = await judge_answer(sample.question, raw, sample.reference_answer, ctx)
        out = out.model_copy(update={"eval": scores})
    return out


async def answer_cited(
    sample: PaperQuestion,
    ctx: RunContext,
    res: CapstoneResources,
    chunks: Sequence[ChunkRec],
    *,
    rerank_max: float | None,
    tau: float | None = None,
    retry_on_error: bool = False,
) -> QaOutput:
    out = _base_output(sample, chunks, res, rerank_max=rerank_max, mode="cited")
    labeled = _label_chunks(chunks)

    if tau is not None:
        async with ctx.stage("gate"):
            scores = [rerank_max] if rerank_max is not None else []
            if not gate([s for s in scores if s is not None], tau):
                return out.model_copy(
                    update={
                        "gated": True,
                        "abstained": True,
                        "abstain_reason": "low_confidence",
                        "answer": CitedAnswer(answerable=False, answer="", citations=[]),
                    }
                )

    error: str | None = None
    retries = 0
    answer: CitedAnswer | None = None
    raw = ""
    for attempt in range(2 if retry_on_error else 1):
        async with ctx.stage("generate"):
            result = await ctx.chat(
                "generator",
                cited_messages(sample.question, labeled, error=error),
                response_format=CITED_ANSWER_FORMAT,
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE,
            )
        raw = (result.content or "").strip()
        try:
            answer = CitedAnswer.model_validate_json(raw)
        except Exception:
            # Soft-parse: tolerate dicts wrapped in fences.
            try:
                answer = CitedAnswer.model_validate(json.loads(raw))
            except Exception:
                answer = CitedAnswer(answerable=False, answer="", citations=[])
                error = "could not parse CitedAnswer JSON"
                retries = attempt
                if not retry_on_error:
                    break
                continue

        if not retry_on_error:
            break
        async with ctx.stage("validate"):
            errors = validate_citations(answer, out.context_ids, out.context_texts)
        if not errors:
            break
        error = "; ".join(errors)
        retries = attempt + 1
        if attempt == 0:
            continue
        return out.model_copy(
            update={
                "raw": raw,
                "answer": CitedAnswer(answerable=False, answer="", citations=[]),
                "abstained": True,
                "abstain_reason": "invalid_citations",
                "retries": retries,
            }
        )

    abstained = answer is None or not answer.answerable
    out = out.model_copy(
        update={
            "raw": raw,
            "answer": answer,
            "abstained": abstained,
            "retries": retries,
        }
    )
    if (
        sample.stratum == "answerable"
        and not abstained
        and answer is not None
        and sample.reference_answer
    ):
        async with ctx.unmeasured():
            scores = await judge_answer(
                sample.question, answer.answer, sample.reference_answer, ctx
            )
        out = out.model_copy(update={"eval": scores})
    return out
