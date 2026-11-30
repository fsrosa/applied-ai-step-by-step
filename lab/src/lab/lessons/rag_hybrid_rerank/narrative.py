"""Lesson assembly: prose, claims and scene facts from measured results (pure)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from lesson_contract import Lesson
from lesson_contract.authoring import (
    added,
    callout,
    code,
    format_value,
    removed,
    step,
    updated,
)

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.rag_hybrid_rerank import scenes
from lab.lessons.rag_hybrid_rerank.metrics import METRICS, RAGAS_VERSION
from lab.lessons.rag_hybrid_rerank.slices import (
    call_latency_p50,
    is_common,
    is_rare,
    lexical_gap_example,
    rare_share,
    slice_mean,
)
from lab.lessons.rag_hybrid_rerank.variants import DEEP_RERANK_DEPTH, RERANK_DEPTH

LESSON_ID = "rag-hybrid-rerank"
TITLE = "RAG: naive to hybrid to rerank"
SUMMARY = (
    "Vector search blurs exact biomedical terms. Add BM25, fuse rankings with RRF, rerank with a"
    " cross-encoder, and measure what each layer buys in recall, answer quality and latency."
)

_METRIC_DEFS = {spec.id: spec.definition for spec in METRICS}


def _m(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _slice(
    results: LessonResults, variant: str, metric: str, where: Callable[[SampleRecord], bool]
) -> str:
    value = slice_mean(results.variants[variant].records, metric, where)
    return format_value(value, _METRIC_DEFS[metric])


def _share(results: LessonResults, variant: str = "vector_only") -> str:
    value = rare_share(results.variants[variant].records)
    return format_value(value, _METRIC_DEFS["recall_at_10"])


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _output(record: SampleRecord) -> Mapping[str, Any]:
    raw = record.output
    return raw if isinstance(raw, Mapping) else {}


def _payload(text: str) -> str:
    return la.truncate_payload(text)


def _scene_facts(results: LessonResults) -> scenes.SceneFacts:
    vector_records = results.variants["vector_only"].records
    first = next(r for r in vector_records if r.status == "ok")
    first_out = _output(first)
    corpus = f"{int(first_out.get('corpus_size') or 0):,}"
    top = first_out.get("top_text") or ""
    top_ids = first_out.get("retrieved") or []
    top_pmid = top_ids[0] if top_ids else "?"
    naive_answer = str(first_out.get("answer") or "")
    final = next(r for r in results.variants["hybrid_rerank"].records if r.status == "ok")
    final_answer = str(_output(final).get("answer") or "")

    gap = lexical_gap_example(results)
    if gap is None:
        rare = next((r for r in vector_records if is_rare(r)), first)
        bm25 = next(
            (r for r in results.variants["bm25_only"].records if r.sample_id == rare.sample_id),
            rare,
        )
    else:
        rare, bm25 = gap
    rare_out, bm25_out = _output(rare), _output(bm25)
    gap_hit = bm25_out.get("top_text") or ""
    gap_ids = bm25_out.get("retrieved") or []
    gap_pmid = gap_ids[0] if gap_ids else "?"

    return scenes.SceneFacts(
        corpus=corpus,
        question=_payload(str(first_out.get("question") or "")),
        top_hit=_payload(f"PMID {top_pmid}: {top}"),
        naive_answer=_payload(naive_answer),
        final_answer=_payload(final_answer),
        gap_question=_payload(str(rare_out.get("question") or "")),
        gap_bm25_hit=_payload(f"PMID {gap_pmid}: {gap_hit}"),
        vector_recall=_m(results, "vector_only", "recall_at_10"),
        rare_recall=_slice(results, "vector_only", "recall_at_10", is_rare),
        bm25_recall=_m(results, "bm25_only", "recall_at_10"),
        hybrid_recall=_m(results, "hybrid_rrf", "recall_at_10"),
        rerank_mrr=_m(results, "hybrid_rerank", "mrr"),
        rerank_correct=_m(results, "hybrid_rerank", "answer_correctness"),
        depth_p50=_m(results, "rerank_depth_100", "retrieval_p50_ms"),
        rerank_ms=call_latency_p50(results.variants["hybrid_rerank"].records, "rerank"),
        deep_rerank_ms=call_latency_p50(results.variants["rerank_depth_100"].records, "rerank"),
    )


def _gap_term(results: LessonResults) -> str:
    gap = lexical_gap_example(results)
    record = (
        gap[0] if gap else next(r for r in results.variants["vector_only"].records if is_rare(r))
    )
    terms = _output(record).get("rare_terms") or []
    return str(terms[0]) if terms else "the rare term"


NAIVE_CODE = """\
async def retrieve(question: str, ctx: RunContext, k: int = 10) -> list[Passage]:
    [vector] = (await ctx.embedder.embed([question])).vectors
    rows = await db.fetch(
        "SELECT id, text FROM lab_rag_hybrid_rerank_passages "
        "ORDER BY embedding <=> $1 LIMIT $2",
        vector, k,
    )
    return [Passage(pmid=r["id"], text=r["text"]) for r in rows]

context = "\\n\\n".join(f"[{i}] {p.text}" for i, p in enumerate(top10[:5], 1))
answer = await ctx.chat("generator", render(question, context))
"""

RARE_CODE = """\
RAW_TOKEN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
IDENT = re.compile(r"\\d|[A-Z].*[A-Z]|[A-Za-z0-9]-[A-Za-z0-9]")

def rare_terms(question: str, df: Mapping[str, int], max_df: int = 3) -> list[str]:
    return [
        raw for raw in RAW_TOKEN.findall(question)
        if IDENT.search(raw) and df.get(raw.lower(), 0) <= max_df
    ]
"""

BM25_CODE = """\
TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

def bm25_tokens(text: str) -> list[str]:
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]

index = BM25Okapi([bm25_tokens(p.text) for p in corpus], k1=1.2, b=0.75)

def bm25_search(question: str, k: int = 10) -> list[int]:
    scores = index.get_scores(bm25_tokens(question))
    top = np.argsort(-scores)[:k]
    return [corpus[i].pmid for i in top]
"""

RRF_CODE = """\
def rrf(rankings: Sequence[Sequence[str]], k: int = 60, top_n: int = 10) -> list[str]:
    scores: dict[str, float] = defaultdict(float)
    best: dict[str, int] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] += 1.0 / (k + rank)
            best[doc_id] = min(best.get(doc_id, rank), rank)
    return sorted(scores, key=lambda d: (-scores[d], best[d], d))[:top_n]

vector_ids, bm25_ids = await asyncio.gather(vector_search(q, 50), bm25_search_async(q, 50))
top10 = rrf([vector_ids, bm25_ids])
"""

RERANK_CODE = """\
async def rerank(question: str, candidates: list[Passage], ctx: RunContext, top_n: int = 10):
    result = await ctx.reranker.rerank(
        question, [p.text for p in candidates], top_n=top_n,
    )
    return [candidates[item.index] for item in result.items]

candidates = rrf([vector_ids, bm25_ids], top_n=30)
top10 = await rerank(question, fetch(candidates), ctx)
answer = await generate(question, top10[:5], ctx)
"""

DEPTH_CODE = f"""\
hybrid_rerank:
  candidates: {RERANK_DEPTH}
  rrf_k: 60
  k_retrieve: 10

rerank_depth_100:
  candidates: {DEEP_RERANK_DEPTH}
  rrf_k: 60
  k_retrieve: 10
"""


def build_lesson(results: LessonResults) -> Lesson:
    f = _scene_facts(results)
    v_rec = _m(results, "vector_only", "recall_at_10")
    v_mrr = _m(results, "vector_only", "mrr")
    v_faith = _m(results, "vector_only", "faithfulness")
    v_ac = _m(results, "vector_only", "answer_correctness")
    v_lat = _m(results, "vector_only", "latency_p50_ms")
    v_cost = _m(results, "vector_only", "cost_per_1k_usd")
    rare_share_s = _share(results)
    rare_v = _slice(results, "vector_only", "recall_at_10", is_rare)
    common_v = _slice(results, "vector_only", "recall_at_10", is_common)
    rare_b = _slice(results, "bm25_only", "recall_at_10", is_rare)
    b_rec = _m(results, "bm25_only", "recall_at_10")
    b_p50 = _m(results, "bm25_only", "retrieval_p50_ms")
    h_rec = _m(results, "hybrid_rrf", "recall_at_10")
    h_rare = _slice(results, "hybrid_rrf", "recall_at_10", is_rare)
    h_p50 = _m(results, "hybrid_rrf", "retrieval_p50_ms")
    h_mrr = _m(results, "hybrid_rrf", "mrr")
    r_mrr = _m(results, "hybrid_rerank", "mrr")
    r_rec = _m(results, "hybrid_rerank", "recall_at_10")
    r_ac = _m(results, "hybrid_rerank", "answer_correctness")
    r_faith = _m(results, "hybrid_rerank", "faithfulness")
    r_p50 = _m(results, "hybrid_rerank", "retrieval_p50_ms")
    r_lat = _m(results, "hybrid_rerank", "latency_p50_ms")
    r_cost = _m(results, "hybrid_rerank", "cost_per_1k_usd")
    d_p50 = _m(results, "rerank_depth_100", "retrieval_p50_ms")
    d_rec = _m(results, "rerank_depth_100", "recall_at_10")
    term = _gap_term(results)
    example_q = f.question

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "intermediate",
            "minutes": 12,
            "layout": {"cols": 4, "rows": 3},
            "metrics": results.metrics,
            "goals": [
                {
                    "text": "Why pure vector search misses exact biomedical terms",
                    "step": "lexical-gap",
                },
                {
                    "text": "BM25 as a complement to embeddings, not a replacement",
                    "step": "bm25",
                },
                {
                    "text": "Fusing two rankings with Reciprocal Rank Fusion",
                    "step": "hybrid-rrf",
                },
                {
                    "text": "Cross-encoder reranking and what it costs on CPU",
                    "step": "rerank",
                },
                {
                    "text": "Choosing rerank depth from measurements",
                    "step": "rerank-depth",
                },
            ],
            "steps": [
                step(
                    "naive-vector",
                    short="Naive vector",
                    chapter="problem",
                    title="Vector search alone: fluent answers on partial context",
                    body=[
                        (
                            "A literature assistant answers biomedical questions such as"
                            f' *"{example_q}"* from {f.corpus} PubMed abstracts. The first version'
                            " embeds the question with qwen3-embedding-8b, takes the 10 nearest"
                            " abstracts by cosine similarity in pgvector, and sends the top 5 to"
                            " the model."
                        ),
                        (
                            f"It finds **{v_rec}** of the relevant abstracts in its top 10, and the"
                            f" first relevant hit lands at MRR **{v_mrr}**. The answers read well:"
                            f" faithfulness is {v_faith}. Against the BioASQ reference answers,"
                            f" answer correctness is **{v_ac}**."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Faithfulness only says the answer matches the context it was given. It"
                        " cannot see the abstracts retrieval never returned. That is why it is"
                        " measured next to recall and answer correctness.",
                    ),
                    changes=[
                        added("qwen3-embedding-8b embeddings, 1,024 dims"),
                        added("pgvector exact cosine top-10"),
                        added("Top 5 abstracts sent to the LLM"),
                    ],
                    code=code(
                        "python",
                        NAIVE_CODE,
                        caption="Naive retrieval: one embedding, one nearest-neighbour query",
                    ),
                    scene=scenes.naive_vector(f),
                    **la.step_fields(results, "vector_only"),
                ),
                step(
                    "lexical-gap",
                    short="Lexical gap",
                    chapter="problem",
                    title="Where vectors miss: rare exact terms",
                    body=[
                        (
                            "Split the questions by whether they contain a **rare term**: an"
                            " identifier-shaped token that appears in at most 3 abstracts, such as"
                            f" a gene symbol, a drug name or an acronym. {rare_share_s} of the"
                            " questions have one."
                        ),
                        (
                            f"On those questions vector recall@10 is **{rare_v}**, against"
                            f' {common_v} on the rest. A dense embedding places *"{term}"*'
                            " near related concepts. The question needs that exact string."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "An average recall can look fine while a whole class of questions fails."
                        " Slice the eval set by query type before calling a retriever good enough.",
                    ),
                    changes=[
                        updated("Questions sliced by rare terms"),
                        updated("Same pipeline, same numbers"),
                    ],
                    code=code(
                        "python",
                        RARE_CODE,
                        caption="A rare term is identifier-shaped and appears in few documents",
                    ),
                    scene=scenes.lexical_gap(f),
                    **la.step_fields(results, "vector_only"),
                ),
                step(
                    "bm25",
                    short="BM25",
                    chapter="technique",
                    title="BM25: score the exact terms",
                    body=[
                        (
                            "BM25 ranks abstracts by term overlap, weighting each term by how rare"
                            f" it is in the corpus. It runs in-process over the same {f.corpus}"
                            " abstracts: no model, no network call."
                        ),
                        (
                            f"On rare-term questions BM25 reaches **{rare_b}** recall@10 against"
                            f" {rare_v} for vectors. Overall it scores {b_rec} against {v_rec}."
                            " The two retrievers fail on different questions. Retrieval p50 drops"
                            f" to {b_p50} because there is no embedding call."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "In technical text, BM25 quality is mostly tokenization. Keep digits and"
                        " inner hyphens so *IL-6* and *IL-2* stay different tokens.",
                    ),
                    changes=[
                        added("BM25 index over the same abstracts"),
                        removed("Vector search (this experiment only)"),
                        updated("No LLM call: retrieval measured alone"),
                    ],
                    code=code(
                        "python",
                        BM25_CODE,
                        caption="In-process BM25 with an identifier-preserving tokenizer",
                    ),
                    scene=scenes.bm25(f),
                    **la.step_fields(results, "bm25_only"),
                ),
                step(
                    "hybrid-rrf",
                    short="Hybrid + RRF",
                    chapter="technique",
                    title="Hybrid retrieval: fuse both rankings by rank",
                    body=[
                        (
                            "Run both retrievers concurrently, take the top 50 from each, and merge"
                            " them with **Reciprocal Rank Fusion**: every abstract scores the sum"
                            " of `1 / (60 + rank)` over the lists it appears in. RRF uses ranks"
                            " only, so cosine similarities and BM25 scores never need to be"
                            " calibrated against each other."
                        ),
                        (
                            f"Recall@10 rises to **{h_rec}** (vector alone: {v_rec}; BM25 alone:"
                            f" {b_rec}), and to {h_rare} on rare-term questions. Retrieval p50 is"
                            f" {h_p50}: the BM25 leg finishes while the embedding call is still in"
                            " flight."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "RRF is the cheapest win in retrieval: no training, one parameter, and"
                        " robust when one retriever is badly wrong for a given query.",
                    ),
                    changes=[
                        added("Vector and BM25 legs run concurrently"),
                        added("RRF fusion, k = 60, 50 per leg"),
                        updated(f"Recall@10 {v_rec} to {h_rec}"),
                    ],
                    code=code("python", RRF_CODE, caption="Reciprocal Rank Fusion in ten lines"),
                    in_production=[
                        (
                            "In enterprise search systems built on managed search services and on"
                            " Postgres with pgvector, pure vector retrieval kept missing queries"
                            " that contained part numbers, product codes and internal acronyms."
                            " Adding keyword search and fusing the two rankings with RRF was the"
                            " cheapest recall gain available: no model to train and nothing to tune"
                            " but `k`."
                        ),
                        (
                            "Score-based blending (weighted sums of BM25 and cosine) looked"
                            " attractive but drifted whenever the corpus or the embedding model"
                            " changed. Rank-based fusion did not, which made it the safer default."
                        ),
                    ],
                    scene=scenes.hybrid_rrf(f),
                    **la.step_fields(results, "hybrid_rrf"),
                ),
                step(
                    "rerank",
                    short="Rerank",
                    chapter="technique",
                    title="Rerank: read the question and the abstract together",
                    body=[
                        (
                            "Fusion gets relevant abstracts into the top 30; it does not order them"
                            " well. A **cross-encoder** (bge-reranker-base, self-hosted on CPU)"
                            " reads each question-abstract pair jointly, scores it, and reorders"
                            " the 30 candidates. Only the new top 5 reach the model."
                        ),
                        (
                            f"On this BioASQ slice the cross-encoder does **not** lift the ranking:"
                            f" MRR moves from {h_mrr} (fusion) to {r_mrr}, recall@10 to {r_rec}."
                            f" Answer correctness is {v_ac} for naive vector vs {r_ac} after"
                            f" rerank; faithfulness stays {r_faith}. What clearly moves is"
                            f" latency: retrieval p50 {r_p50}, end to end {r_lat}."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "Retrieve wide, then measure the reranker. Bi-encoders and BM25 are for"
                        " recall; a cross-encoder only earns its latency when MRR or answers"
                        " improve on your corpus.",
                    ),
                    changes=[
                        added("Cross-encoder rerank of the RRF top 30"),
                        updated("Top 5 after rerank sent to the LLM"),
                        updated(f"MRR {h_mrr} to {r_mrr} (no gain here)"),
                    ],
                    code=code(
                        "python",
                        RERANK_CODE,
                        caption="Rerank through the gateway's /rerank route",
                    ),
                    in_production=[
                        (
                            "Managed semantic rankers and self-hosted cross-encoders behaved the"
                            " same way in production: large gains in the order of the first few"
                            " results, near-zero gain in recall, and latency that grows linearly"
                            " with the number of candidates. Teams that capped reranking at a few"
                            " dozen candidates kept the ranking gains without a visible latency"
                            " regression."
                        ),
                    ],
                    scene=scenes.rerank(f),
                    **la.step_fields(results, "hybrid_rerank"),
                ),
                step(
                    "rerank-depth",
                    short="Rerank depth",
                    chapter="tradeoff",
                    title="Rerank 100 candidates? Latency grows, recall barely moves",
                    body=[
                        (
                            "A cross-encoder pays one full forward pass per candidate, on every"
                            f" query. Reranking the top 100 instead of the top 30 takes retrieval"
                            f" p50 from {r_p50} to **{d_p50}**."
                        ),
                        (
                            f"Recall@10 moves from {r_rec} to {d_rec}: the extra candidates do not"
                            " help on this set. On CPU, depth 100 adds latency to every query"
                            " without a recall win."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "Reranker latency sits on the critical path of every request. Pick the"
                        " depth from a recall-versus-depth measurement, not from intuition.",
                    ),
                    changes=[
                        updated("Rerank depth 30 to 100"),
                        updated(f"Retrieval p50 {r_p50} to {d_p50}"),
                        updated(f"Recall@10 {r_rec} to {d_rec}"),
                    ],
                    code=code(
                        "yaml",
                        DEPTH_CODE,
                        caption="Depth is configuration, measured per release",
                    ),
                    in_production=[
                        (
                            "Rerank depth was one of the few retrieval settings worth re-measuring"
                            " at every release. When candidate lists grew with the corpus, p95"
                            " latency regressed quietly long before anyone noticed a quality"
                            " change."
                        ),
                    ],
                    scene=scenes.rerank_depth(f),
                    **la.step_fields(results, "rerank_depth_100"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap: what each layer bought",
                    body=[
                        (
                            "**BM25** recovers exact-term questions that embeddings blur. **RRF**"
                            " combines both rankings without calibrating scores, raising"
                            f" recall@10 from {v_rec} to {h_rec}."
                            " A **cross-encoder** on the fused list did not improve ranking here:"
                            f" MRR {h_mrr} → {r_mrr}, answer correctness {v_ac} → {r_ac}."
                        ),
                        (
                            f"The measurable cost is latency, not money: cost per 1k questions is"
                            f" {v_cost} vs {r_cost}, while end-to-end p50 went from {v_lat} to"
                            f" {r_lat} because the reranker runs on CPU. Depth 100 did not buy"
                            f" recall ({r_rec} → {d_rec})."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Measure retrieval and answers on the same questions. Hybrid fusion helped"
                        " recall; the cross-encoder's win is not guaranteed - check MRR and answer"
                        " correctness before paying the latency.",
                    ),
                    scene=scenes.recap(f),
                    **la.step_fields(results, "hybrid_rerank"),
                ),
            ],
            "provenance": results.provenance,
        }
    )


CLAIMS = [
    Claim(
        "Vector recall is lower on rare-term questions",
        lambda r: (
            (slice_mean(r.variants["vector_only"].records, "recall_at_10", is_rare) or 0)
            < (slice_mean(r.variants["vector_only"].records, "recall_at_10", is_common) or 1)
        ),
    ),
    Claim(
        "BM25 beats vectors on rare-term questions",
        lambda r: (
            (slice_mean(r.variants["bm25_only"].records, "recall_at_10", is_rare) or 0)
            > (slice_mean(r.variants["vector_only"].records, "recall_at_10", is_rare) or 1)
        ),
    ),
    Claim(
        "Hybrid RRF beats vector-only recall",
        lambda r: _rate(r, "hybrid_rrf", "recall_at_10") > _rate(r, "vector_only", "recall_at_10"),
    ),
    Claim(
        "BM25 retrieval is faster than vector retrieval (no embedding call)",
        lambda r: (
            _rate(r, "bm25_only", "retrieval_p50_ms") < _rate(r, "vector_only", "retrieval_p50_ms")
        ),
    ),
    Claim(
        "Rerank does not improve MRR over fusion on this corpus",
        lambda r: _rate(r, "hybrid_rerank", "mrr") <= _rate(r, "hybrid_rrf", "mrr"),
    ),
    Claim(
        "Rerank adds retrieval latency",
        lambda r: (
            _rate(r, "hybrid_rerank", "retrieval_p50_ms")
            > _rate(r, "hybrid_rrf", "retrieval_p50_ms")
        ),
    ),
    Claim(
        "Reranked answers are not more correct than naive vector here",
        lambda r: (
            _rate(r, "hybrid_rerank", "answer_correctness")
            <= _rate(r, "vector_only", "answer_correctness")
        ),
    ),
    Claim(
        "Depth 100 does not raise recall over depth 30",
        lambda r: (
            _rate(r, "rerank_depth_100", "recall_at_10")
            <= _rate(r, "hybrid_rerank", "recall_at_10") + 0.01
            and (
                _rate(r, "rerank_depth_100", "retrieval_p50_ms")
                >= _rate(r, "hybrid_rerank", "retrieval_p50_ms")
            )
        ),
    ),
]

NOTES = (
    f"Corpus = abstracts relevant to any BioASQ test question (exact pgvector scan, 1,024-d"
    f" qwen3-embedding-8b, no query instruction). Rerank depths {RERANK_DEPTH} and"
    f" {DEEP_RERANK_DEPTH} on TEI bge-reranker-base. Ragas {RAGAS_VERSION} Faithfulness +"
    " FactualCorrectness(mode=f1); costs at OpenCode Go list prices.",
)
