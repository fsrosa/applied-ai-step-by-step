"""One pure scene builder per step. Numbers and payloads arrive in `SceneFacts`."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from lesson_contract import Badge, Entity, Link, Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene, sequence
from lesson_contract.models import EntityKind, EntityStatus


@dataclass(frozen=True)
class SceneFacts:
    papers: str
    sample_size: str
    question: str
    paper_title: str
    naive_answer: str
    cited_payload: str
    gated_question: str
    answered_question: str
    answered_payload: str
    tau: str
    tau_strict: str
    naive_correct: str
    hybrid_correct: str
    cited_citations: str
    guarded_abstention: str
    answered_unanswerable: str
    evidence_in_context: str
    gated_rate: str
    invalid_citation: str
    abstained_answerable: str
    strict_answered_unanswerable: str
    strict_abstained_answerable: str
    failure_retrieval: str
    failure_generation: str


_CELLS: dict[str, tuple[EntityKind, str, int, int, str | None]] = {
    "papers": ("document", "Research papers", 0, 0, None),
    "parser": ("processor", "Parser", 1, 0, "pypdf text layer"),
    "chunker": ("processor", "Chunker", 2, 0, "fixed 400-token windows"),
    "embedder": ("embedder", "qwen3-embedding-8b", 3, 0, "1,024 dims"),
    "bm25": ("search_index", "BM25", 2, 1, "per paper"),
    "vector": ("vector_db", "pgvector", 3, 1, "filtered by paper"),
    "user": ("client", "Reader", 0, 2, "asks about one paper"),
    "app": ("service", "Q&A service", 1, 2, None),
    "retriever": ("retriever", "Retriever", 2, 2, "vector top-5"),
    "reranker": ("reranker", "Reranker", 3, 2, "bge-reranker-base · CPU"),
    "gate": ("guardrail", "Confidence gate", 4, 2, "rerank ≥ τ"),
    "llm": ("llm", "DeepSeek V4.1 Flash", 5, 2, "chat-small"),
    "validator": ("validator", "Citation check", 6, 2, "ids + overlap, 1 retry"),
    "observability": ("observability", "Langfuse", 1, 3, "trace per request"),
    "judge": ("evaluator", "Judge", 5, 3, "Ragas · GPT-6 Luna"),
    "dataset": ("dataset", "Qasper test set", 6, 3, None),
}


def _entity(
    id: str,
    status: EntityStatus = "active",
    badges: Iterable[Badge] = (),
    sublabel: str | None = None,
    facts: SceneFacts | None = None,
) -> Entity:
    kind, label, col, row, default = _CELLS[id]
    if id == "papers" and facts is not None:
        default = f"{facts.papers} arXiv PDFs"
    if id == "dataset" and facts is not None:
        default = f"{facts.sample_size} questions"
    return entity(
        id,
        kind,
        label,
        col,
        row,
        sublabel=sublabel if sublabel is not None else default,
        status=status,
        badges=list(badges),
    )


def _ingest_links(*, bm25: bool = False) -> list[Link]:
    links = [
        link("papers", "parser"),
        link("parser", "chunker"),
        link("chunker", "embedder"),
        link("embedder", "vector"),
    ]
    if bm25:
        links.append(link("chunker", "bm25"))
    return links


def _query_links(*, bm25: bool, rerank: bool, gated: bool) -> list[Link]:
    links = [
        link("user", "app", arrow="both"),
        link("app", "retriever", arrow="both"),
        link("retriever", "vector", arrow="both"),
    ]
    if bm25:
        links.append(link("retriever", "bm25", arrow="both"))
    if rerank and not gated:
        links.append(link("retriever", "reranker", arrow="both"))
        links.append(link("reranker", "llm", arrow="both"))
    elif rerank and gated:
        links += [
            link("retriever", "reranker", arrow="both"),
            link("reranker", "gate", arrow="both"),
            link("gate", "llm", arrow="both"),
            link("llm", "validator", arrow="both"),
        ]
    else:
        links.append(link("retriever", "llm", arrow="both"))
    return links


def _naive_entities(f: SceneFacts, *, llm_status: EntityStatus = "active") -> list[Entity]:
    return [
        _entity("papers", facts=f),
        _entity("parser"),
        _entity("chunker"),
        _entity("embedder"),
        _entity("vector"),
        _entity("user"),
        _entity("app"),
        _entity("retriever", sublabel="vector top-5"),
        _entity(
            "llm",
            llm_status,
            badges=[badge(f"correct {f.naive_correct}", "info")],
        ),
    ]


def naive(f: SceneFacts) -> Scene:
    return scene(
        entities=_naive_entities(f),
        links=_ingest_links() + _query_links(bm25=False, rerank=False, gated=False),
        flows=sequence(
            flow("ask", "user", "app", payload=f.question),
            flow("retrieve", "app", "retriever"),
            flow("search", "retriever", "vector", label="cosine top-5"),
            flow("hits", "vector", "retriever", kind="response"),
            flow("to-llm", "retriever", "llm"),
            flow("answer", "llm", "retriever", kind="response", payload=f.naive_answer),
            flow("back", "retriever", "app", kind="response"),
            flow("reply", "app", "user", kind="response"),
        ),
        groups=[group("ingest", "Ingestion", "papers", "parser", "chunker", "embedder")],
    )


def _patch_llm_badge(entities: list[Entity], text: str, tone: str = "bad") -> list[Entity]:
    out: list[Entity] = []
    for e in entities:
        if e.id == "llm":
            out.append(e.model_copy(update={"badges": [badge(text, tone)]}))  # type: ignore[arg-type]
        else:
            out.append(e)
    return out


def confidently_wrong(f: SceneFacts) -> Scene:
    entities = _patch_llm_badge(
        _naive_entities(f, llm_status="error"),
        f"guesses on {f.answered_unanswerable}",
        "bad",
    )
    return scene(
        entities=entities,
        links=_ingest_links() + _query_links(bm25=False, rerank=False, gated=False),
        flows=sequence(
            flow("ask", "user", "app", payload=f.question),
            flow("retrieve", "app", "retriever"),
            flow("search", "retriever", "vector"),
            flow("hits", "vector", "retriever", kind="response"),
            flow("to-llm", "retriever", "llm"),
            flow("guess", "llm", "retriever", kind="error", payload=f.naive_answer),
            flow("back", "retriever", "app", kind="response"),
            flow("reply", "app", "user", kind="error"),
        ),
        groups=[group("ingest", "Ingestion", "papers", "parser", "chunker", "embedder")],
    )


def retrieval(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("papers", facts=f),
            _entity("parser", sublabel="Docling layout, OCR off"),
            _entity("chunker", sublabel="sections ≤ 450 tokens"),
            _entity("embedder"),
            _entity("bm25"),
            _entity("vector"),
            _entity("user"),
            _entity("app"),
            _entity("retriever", sublabel="hybrid RRF top-30"),
            _entity("reranker"),
            _entity(
                "llm",
                badges=[badge(f"correct {f.hybrid_correct}", "info")],
            ),
        ],
        links=_ingest_links(bm25=True) + _query_links(bm25=True, rerank=True, gated=False),
        flows=sequence(
            flow("ask", "user", "app", payload=f.question),
            flow("retrieve", "app", "retriever"),
            [
                flow("vector", "retriever", "vector", label="top-30"),
                flow("lexical", "retriever", "bm25", label="top-30"),
            ],
            [
                flow("vh", "vector", "retriever", kind="response"),
                flow("bh", "bm25", "retriever", kind="response"),
            ],
            flow("rerank", "retriever", "reranker", label="30 candidates"),
            flow("top", "reranker", "llm", kind="response", label="top-5"),
            flow("answer", "llm", "reranker", kind="response"),
            flow("back", "reranker", "retriever", kind="response"),
            flow("to-app", "retriever", "app", kind="response"),
            flow("reply", "app", "user", kind="response"),
        ),
        groups=[
            group("ingest", "Ingestion", "papers", "parser", "chunker", "embedder"),
            group("retrieval", "Retrieval", "bm25", "vector", "retriever", "reranker"),
        ],
    )


def citations(f: SceneFacts) -> Scene:
    base = retrieval(f)
    entities = []
    for e in base.entities:
        if e.id == "llm":
            entities.append(
                e.model_copy(update={"badges": [badge(f"citations {f.cited_citations}", "info")]})
            )
        else:
            entities.append(e)
    return scene(
        entities=entities,
        links=list(base.links),
        flows=sequence(
            flow("ask", "user", "app", payload=f.question),
            flow("retrieve", "app", "retriever"),
            flow("rerank", "retriever", "reranker", label="30 candidates"),
            flow("to-llm", "reranker", "llm"),
            flow("answer", "llm", "reranker", kind="response", payload=f.cited_payload),
            flow("back", "reranker", "retriever", kind="response"),
            flow("to-app", "retriever", "app", kind="response"),
            flow("reply", "app", "user", kind="response"),
        ),
        groups=list(base.groups),
    )


def guardrails(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("papers", facts=f),
            _entity("parser", sublabel="Docling layout, OCR off"),
            _entity("chunker", sublabel="sections ≤ 450 tokens"),
            _entity("embedder"),
            _entity("bm25"),
            _entity("vector"),
            _entity("user"),
            _entity("app"),
            _entity("retriever", sublabel="hybrid RRF top-30"),
            _entity("reranker"),
            _entity(
                "gate",
                badges=[badge(f"skips {f.gated_rate}", "warning")],
            ),
            _entity("llm"),
            _entity(
                "validator",
                badges=[badge(f"invalid ids {f.invalid_citation}", "info")],
            ),
        ],
        links=_ingest_links(bm25=True) + _query_links(bm25=True, rerank=True, gated=True),
        flows=sequence(
            # Answered path
            flow("ask", "user", "app", payload=f.answered_question),
            flow("retrieve", "app", "retriever"),
            flow("rerank", "retriever", "reranker", label="30 candidates"),
            flow("to-gate", "reranker", "gate"),
            flow("to-llm", "gate", "llm"),
            flow("to-val", "llm", "validator"),
            flow("ok", "validator", "llm", kind="response", payload=f.answered_payload),
            flow("back-g", "llm", "gate", kind="response"),
            flow("back-r", "gate", "reranker", kind="response"),
            flow("back-ret", "reranker", "retriever", kind="response"),
            flow("to-app", "retriever", "app", kind="response"),
            flow("reply", "app", "user", kind="response"),
            # Gated path
            flow("ask2", "user", "app", payload=f.gated_question),
            flow("retrieve2", "app", "retriever"),
            flow("rerank2", "retriever", "reranker"),
            flow("to-gate2", "reranker", "gate"),
            flow(
                "abstain",
                "gate",
                "reranker",
                kind="response",
                label="abstain (no LLM call)",
            ),
            flow("back2", "reranker", "retriever", kind="response"),
            flow("to-app2", "retriever", "app", kind="response"),
            flow("reply2", "app", "user", kind="response", label="abstain"),
        ),
        groups=[
            group("ingest", "Ingestion", "papers", "parser", "chunker", "embedder"),
            group("retrieval", "Retrieval", "bm25", "vector", "retriever", "reranker"),
            group("answer", "Guarded answer", "gate", "llm", "validator"),
        ],
    )


def strict_gate_scene(f: SceneFacts) -> Scene:
    base = guardrails(f)
    entities = []
    for e in base.entities:
        if e.id == "gate":
            entities.append(
                e.model_copy(
                    update={
                        "status": "warning",
                        "sublabel": f"rerank ≥ {f.tau_strict}",
                        "badges": [
                            badge(
                                f"refuses {f.strict_abstained_answerable} answerable",
                                "warning",
                            )
                        ],
                    }
                )
            )
        else:
            entities.append(e)
    return scene(
        entities=entities,
        links=list(base.links),
        flows=list(base.flows),
        groups=list(base.groups),
    )


def evals_traces(f: SceneFacts) -> Scene:
    base = guardrails(f)
    entities = [
        *base.entities,
        _entity("observability"),
        _entity(
            "judge",
            badges=[
                badge(f"retrieval {f.failure_retrieval}", "info"),
                badge(f"generation {f.failure_generation}", "info"),
            ],
        ),
        _entity("dataset", facts=f),
    ]
    links = [
        *base.links,
        link("app", "observability", style="dashed", label="spans"),
        link("validator", "judge", style="dashed"),
        link("dataset", "judge", style="dashed", label="reference"),
    ]
    flows = [
        *base.flows,
        flow("spans", "app", "observability", kind="event", label="stage spans"),
        flow("score", "validator", "judge", kind="event", label="score"),
        flow("ref", "dataset", "judge", kind="event", label="reference"),
    ]
    groups = [*base.groups, group("evals", "Evals", "judge", "dataset")]
    return scene(entities=entities, links=links, flows=flows, groups=groups)


def recap(f: SceneFacts) -> Scene:
    s = evals_traces(f)
    entities = [
        e.model_copy(update={"status": "active" if e.status == "warning" else e.status})
        for e in s.entities
    ]
    return scene(entities=entities, links=list(s.links), flows=list(s.flows), groups=list(s.groups))


strict_gate = strict_gate_scene
