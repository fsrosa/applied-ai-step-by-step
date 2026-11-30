"""One pure scene builder per step. Every number and payload arrives in `SceneFacts`, which
`narrative.py` derives from the cached results."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from lesson_contract import Badge, Entity, Flow, Link, Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene, sequence
from lesson_contract.models import EntityKind, EntityStatus, LinkStyle


@dataclass(frozen=True)
class SceneFacts:
    corpus: str  # "6,080"
    question: str  # step 1 example question (payload)
    top_hit: str  # "PMID …: excerpt" (payload)
    naive_answer: str  # payload
    final_answer: str  # payload
    gap_question: str  # step 2 example question (payload)
    gap_bm25_hit: str  # payload
    vector_recall: str
    rare_recall: str
    bm25_recall: str
    hybrid_recall: str
    rerank_mrr: str
    rerank_correct: str
    depth_p50: str
    rerank_ms: float | None  # measured rerank call p50, depth 30
    deep_rerank_ms: float | None  # depth 100


_CELLS: dict[str, tuple[EntityKind, str, int, int, str | None]] = {
    "user": ("client", "Question", 0, 1, "BioASQ test set"),
    "app": ("service", "RAG service", 1, 1, "Python"),
    "retriever": ("retriever", "Retriever", 2, 1, None),
    "embedder": ("embedder", "qwen3-embedding-8b", 2, 0, "1,024 dims"),
    "vector": ("vector_db", "pgvector", 3, 0, None),
    "bm25": ("search_index", "BM25", 3, 2, "in-process"),
    "reranker": ("reranker", "Cross-encoder", 3, 1, "bge-reranker-base · CPU"),
    "llm": ("llm", "LLM", 1, 2, "via LiteLLM"),
    "judge": ("evaluator", "Ragas judge", 0, 2, "faithfulness + correctness"),
}


def _entity(
    id: str,
    status: EntityStatus = "active",
    badges: Iterable[Badge] = (),
    sublabel: str | None = None,
    facts: SceneFacts | None = None,
) -> Entity:
    kind, label, col, row, default = _CELLS[id]
    if id == "vector" and facts is not None:
        default = f"{facts.corpus} abstracts"
    return entity(
        id,
        kind,
        label,
        col,
        row,
        sublabel=sublabel or default,
        status=status,
        badges=badges,
    )


def _links(*, bm25: bool, reranker: bool, muted: Iterable[str] = ()) -> list[Link]:
    quiet = set(muted)

    def style(id: str, default: LinkStyle = "solid") -> LinkStyle:
        return "muted" if id in quiet else default

    out = [
        link("user", "app", arrow="both"),
        link("app", "retriever", arrow="both"),
        link("retriever", "embedder", arrow="both", label="embed query", style=style("embedder")),
        link("retriever", "vector", arrow="both", label="cosine top-k", style=style("vector")),
    ]
    if bm25:
        out.append(link("retriever", "bm25", arrow="both"))
    if reranker:
        out.append(link("retriever", "reranker", arrow="both"))
    out += [
        link("app", "llm", arrow="both", style=style("llm")),
        link("app", "judge", label="offline eval", style=style("judge", "dashed")),
    ]
    return out


def _answer_flows(answer: str) -> list[Flow | list[Flow]]:
    return [
        flow("generate", "app", "llm", label="question + top 5"),
        flow("answer", "llm", "app", kind="response", payload=answer),
        [
            flow("reply", "app", "user", kind="response"),
            flow("score", "app", "judge", kind="event", label="score answer"),
        ],
    ]


def _hybrid_flows(f: SceneFacts, depth: int | None) -> list[Flow | list[Flow]]:
    beats: list[Flow | list[Flow]] = [
        flow("ask", "user", "app", payload=f.question),
        flow("retrieve", "app", "retriever"),
        [
            flow("embed", "retriever", "embedder", label="embed query"),
            flow("lexical", "retriever", "bm25", label=f"BM25 top-{max(50, depth or 0)}"),
        ],
        [
            flow("embedding", "embedder", "retriever", kind="response"),
            flow("lexical-hits", "bm25", "retriever", kind="response"),
        ],
        flow("search", "retriever", "vector", label=f"cosine top-{max(50, depth or 0)}"),
        flow("vector-hits", "vector", "retriever", kind="response"),
    ]
    if depth is not None:
        ms = f.rerank_ms if depth == 30 else f.deep_rerank_ms
        beats += [
            flow(
                "rerank",
                "retriever",
                "reranker",
                label=f"{depth} candidates",
                duration_ms=round(ms) if ms is not None else None,
            ),
            flow("reordered", "reranker", "retriever", kind="response", label="reordered"),
            flow("top", "retriever", "app", kind="response", label="top 10"),
        ]
    else:
        beats.append(flow("top", "retriever", "app", kind="response", label="RRF top-10"))
    return beats


def naive_vector(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("user"),
            _entity("app"),
            _entity("retriever", sublabel="vector top-10"),
            _entity("embedder"),
            _entity("vector", badges=[badge(f"recall@10 {f.vector_recall}", "info")], facts=f),
            _entity("llm"),
            _entity("judge", "idle"),
        ],
        links=_links(bm25=False, reranker=False),
        flows=sequence(
            flow("ask", "user", "app", label="question", payload=f.question),
            flow("retrieve", "app", "retriever"),
            flow("embed", "retriever", "embedder", label="embed query"),
            flow("embedding", "embedder", "retriever", kind="response"),
            flow("search", "retriever", "vector", label="cosine top-10"),
            flow("hits", "vector", "retriever", kind="response", payload=f.top_hit),
            flow("top", "retriever", "app", kind="response", label="top 5 abstracts"),
            *_answer_flows(f.naive_answer),
        ),
    )


def lexical_gap(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("user"),
            _entity("app"),
            _entity("retriever", sublabel="vector top-10"),
            _entity("embedder"),
            _entity(
                "vector",
                "warning",
                badges=[
                    badge(f"recall@10 {f.vector_recall}", "info"),
                    badge(f"rare: {f.rare_recall}", "warning"),
                ],
                facts=f,
            ),
            _entity("llm", "idle"),
            _entity("judge", "idle"),
        ],
        links=_links(bm25=False, reranker=False),
        flows=sequence(
            flow("ask", "user", "app", label="rare-term question", payload=f.gap_question),
            flow("retrieve", "app", "retriever"),
            flow("embed", "retriever", "embedder", label="embed query"),
            flow("embedding", "embedder", "retriever", kind="response"),
            flow("search", "retriever", "vector", label="cosine top-10"),
            flow("miss", "vector", "retriever", kind="error", label="0 relevant in top 10"),
        ),
    )


def bm25(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("user"),
            _entity("app"),
            _entity("retriever", sublabel="BM25 top-10"),
            _entity("embedder", "muted"),
            _entity("vector", "muted", facts=f),
            _entity("bm25", badges=[badge(f"recall@10 {f.bm25_recall}", "info")]),
            _entity("llm", "muted"),
            _entity("judge", "muted"),
        ],
        links=_links(bm25=True, reranker=False, muted=("embedder", "vector", "llm", "judge")),
        flows=sequence(
            flow("ask", "user", "app", label="rare-term question", payload=f.gap_question),
            flow("retrieve", "app", "retriever"),
            flow("lexical", "retriever", "bm25", label="term match"),
            flow("lexical-hits", "bm25", "retriever", kind="response", payload=f.gap_bm25_hit),
            flow("top", "retriever", "app", kind="response", label="BM25 top-10"),
        ),
    )


def hybrid_rrf(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("user"),
            _entity("app"),
            _entity(
                "retriever",
                sublabel="RRF k=60",
                badges=[badge(f"recall@10 {f.hybrid_recall}", "good")],
            ),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("bm25"),
            _entity("llm", "muted"),
            _entity("judge", "muted"),
        ],
        links=_links(bm25=True, reranker=False, muted=("llm", "judge")),
        flows=sequence(*_hybrid_flows(f, None)),
        groups=[group("hybrid", "Hybrid retrieval", "retriever", "embedder", "vector", "bm25")],
    )


def _rerank_entities(f: SceneFacts, *, deep: bool) -> list[Entity]:
    if deep:
        reranker = _entity("reranker", "warning", badges=[badge(f"p50 {f.depth_p50}", "warning")])
    else:
        reranker = _entity("reranker", badges=[badge(f"MRR {f.rerank_mrr}", "good")])
    answering: EntityStatus = "muted" if deep else "active"
    llm_badges = [] if deep else [badge(f"correct {f.rerank_correct}", "good")]
    return [
        _entity("user"),
        _entity("app"),
        _entity("retriever", sublabel="RRF → rerank"),
        _entity("embedder"),
        _entity("vector", facts=f),
        _entity("bm25"),
        reranker,
        _entity("llm", answering, badges=llm_badges),
        _entity("judge", answering),
    ]


_HYBRID_GROUP = ("retriever", "embedder", "vector", "bm25", "reranker")


def rerank(f: SceneFacts) -> Scene:
    return scene(
        entities=_rerank_entities(f, deep=False),
        links=_links(bm25=True, reranker=True),
        flows=sequence(*_hybrid_flows(f, 30), *_answer_flows(f.final_answer)),
        groups=[group("hybrid", "Hybrid retrieval", *_HYBRID_GROUP)],
    )


def rerank_depth(f: SceneFacts) -> Scene:
    return scene(
        entities=_rerank_entities(f, deep=True),
        links=_links(bm25=True, reranker=True, muted=("llm", "judge")),
        flows=sequence(*_hybrid_flows(f, 100)),
        groups=[group("hybrid", "Hybrid retrieval", *_HYBRID_GROUP)],
    )


def recap(f: SceneFacts) -> Scene:
    return scene(
        entities=_rerank_entities(f, deep=False),
        links=_links(bm25=True, reranker=True),
        flows=sequence(*_hybrid_flows(f, 30), *_answer_flows(f.final_answer)),
        groups=[group("hybrid", "Hybrid retrieval", *_HYBRID_GROUP)],
    )
