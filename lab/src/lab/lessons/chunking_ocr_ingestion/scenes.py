"""One pure scene builder per step. Numbers and payloads arrive in `SceneFacts`."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from lesson_contract import Badge, Entity, Flow, Link, Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene, sequence
from lesson_contract.models import EntityKind, EntityStatus


@dataclass(frozen=True)
class SceneFacts:
    docs: str
    pages_total: str
    chunks: str  # current variant chunk count
    question: str
    top_hit: str
    ocr_excerpt: str
    low_text_pages: str
    header_share: str
    pages_ocr: str
    gold_indexed: str
    recall: str
    ingest_per_page: str
    context_tokens: str
    heading_path: str
    hit_label: str  # "hit: p. 34" or "miss"


_CELLS: dict[str, tuple[EntityKind, str, int, int, str | None]] = {
    "pdfs": ("document", "Technical orders", 0, 1, None),
    "parser": ("processor", "Text extraction", 1, 1, None),
    "ocr": ("ocr", "OCR", 1, 0, "RapidOCR · CPU"),
    "chunker": ("processor", "Chunker", 2, 1, None),
    "embedder": ("embedder", "qwen3-embedding-8b", 3, 0, "1,024 dims"),
    "vector": ("vector_db", "pgvector", 4, 1, None),
    "retriever": ("retriever", "Top-k search", 5, 1, "exact cosine"),
    "question": ("client", "Question", 5, 0, "maintenance crew"),
    "qrels": ("evaluator", "Relevant pages", 5, 2, "human-verified"),
}


def _entity(
    id: str,
    status: EntityStatus = "active",
    badges: Iterable[Badge] = (),
    sublabel: str | None = None,
    facts: SceneFacts | None = None,
) -> Entity:
    kind, label, col, row, default = _CELLS[id]
    if id == "pdfs" and facts is not None:
        default = f"{facts.docs} PDFs · {facts.pages_total} pages"
    if id == "vector" and facts is not None:
        default = f"{facts.chunks} chunks"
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


def _base_links(*, ocr: bool, muted: Iterable[str] = ()) -> list[Link]:
    quiet = set(muted)
    out = [
        link("pdfs", "parser"),
        link("parser", "chunker", style="muted" if "parser-chunker" in quiet else "solid"),
        link("chunker", "embedder"),
        link("embedder", "vector"),
        link("vector", "retriever", arrow="both"),
        link("question", "retriever", arrow="both"),
        link("retriever", "qrels", style="dashed", label="score pages"),
    ]
    if ocr:
        out.append(link("parser", "ocr", style="dashed", arrow="both", label="< 200 chars"))
    return out


def _ingest_query_flows(
    f: SceneFacts,
    *,
    ocr: bool = False,
    ocr_all: bool = False,
    miss: bool = False,
) -> list[Flow | list[Flow]]:
    beats: list[Flow | list[Flow]] = [
        flow("pages", "pdfs", "parser", kind="event", label=f"{f.pages_total} pages"),
    ]
    if ocr:
        label = "all pages" if ocr_all else "low-text page"
        beats += [
            flow("ocr-req", "parser", "ocr", kind="request", label=label),
            flow(
                "ocr-res",
                "ocr",
                "parser",
                kind="response",
                payload=f.ocr_excerpt or "OCR text",
            ),
        ]
    beats += [
        flow("chunk", "parser", "chunker", kind="event"),
        flow("embed", "chunker", "embedder", kind="event", label=f"{f.chunks} chunks"),
        flow("index", "embedder", "vector", kind="event"),
        flow("ask", "question", "retriever", kind="request", payload=f.question),
        flow("search", "retriever", "vector", kind="request", label="embed + top-5"),
        flow("hits", "vector", "retriever", kind="response", payload=f.top_hit),
        flow(
            "score",
            "retriever",
            "qrels",
            kind="error" if miss else "event",
            label=f.hit_label,
        ),
    ]
    return beats


def _groups(*, ocr: bool) -> list:
    members = ("pdfs", "parser", "chunker", "embedder")
    if ocr:
        members = ("pdfs", "parser", "ocr", "chunker", "embedder")
    return [
        group("ingest", "Ingestion (offline)", *members),
        group("query", "Query time", "question", "retriever", "qrels"),
    ]


def text_layer(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity("parser", sublabel="pypdf text layer"),
            _entity("chunker", sublabel="fixed 400 tokens"),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("retriever", badges=[badge(f"recall@5 {f.recall}", tone="info")]),
            _entity("question"),
            _entity("qrels"),
        ],
        links=_base_links(ocr=False),
        flows=sequence(*_ingest_query_flows(f)),
        groups=_groups(ocr=False),
    )


def blind_spots(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity(
                "parser",
                status="warning",
                sublabel="pypdf text layer",
                badges=[badge(f"{f.low_text_pages} pages < 200 chars", tone="warning")],
            ),
            _entity(
                "chunker",
                status="warning",
                sublabel="fixed 400 tokens",
                badges=[badge(f"headers in {f.header_share}", tone="warning")],
            ),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("retriever"),
            _entity("question"),
            _entity(
                "qrels",
                badges=[badge(f"indexed {f.gold_indexed}", tone="warning")],
            ),
        ],
        links=_base_links(ocr=False),
        flows=sequence(*_ingest_query_flows(f, miss=True)),
        groups=_groups(ocr=False),
    )


def ocr_fallback(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity("parser", sublabel="pypdf + OCR fallback"),
            _entity(
                "ocr",
                badges=[badge(f"{f.pages_ocr} pages", tone="info")],
            ),
            _entity("chunker", sublabel="fixed 400 tokens"),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("retriever"),
            _entity("question"),
            _entity(
                "qrels",
                badges=[badge(f"indexed {f.gold_indexed}", tone="good")],
            ),
        ],
        links=_base_links(ocr=True),
        flows=sequence(*_ingest_query_flows(f, ocr=True)),
        groups=_groups(ocr=True),
    )


def ocr_everything(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity("parser", status="muted", sublabel="text layer ignored"),
            _entity(
                "ocr",
                status="warning",
                badges=[badge(f"{f.ingest_per_page}/page", tone="warning")],
            ),
            _entity("chunker", sublabel="fixed 400 tokens"),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("retriever"),
            _entity("question"),
            _entity("qrels"),
        ],
        links=_base_links(ocr=True),
        flows=sequence(*_ingest_query_flows(f, ocr=True, ocr_all=True)),
        groups=_groups(ocr=True),
    )


def recursive(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity("parser", sublabel="pypdf + OCR fallback"),
            _entity("ocr", status="idle"),
            _entity(
                "chunker",
                sublabel="recursive 400 / 60 overlap",
                badges=[badge(f"recall@5 {f.recall}", tone="info")],
            ),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity("retriever"),
            _entity("question"),
            _entity("qrels"),
        ],
        links=_base_links(ocr=True),
        flows=sequence(*_ingest_query_flows(f, ocr=True)),
        groups=_groups(ocr=True),
    )


def layout_aware(f: SceneFacts) -> Scene:
    badges_parser = [badge("headers removed", tone="good")] if f.header_share in {"0%", "0"} else []
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity(
                "parser",
                sublabel="Docling layout model",
                badges=badges_parser,
            ),
            _entity("ocr", sublabel="bitmap regions only"),
            _entity("chunker", sublabel="sections + heading path"),
            _entity("embedder"),
            _entity("vector", facts=f),
            _entity(
                "retriever",
                badges=[badge(f"recall@5 {f.recall}", tone="good")],
            ),
            _entity("question"),
            _entity("qrels"),
        ],
        links=_base_links(ocr=True),
        flows=sequence(*_ingest_query_flows(f, ocr=True)),
        groups=_groups(ocr=True),
    )


def chunk_size(f: SceneFacts) -> Scene:
    return scene(
        entities=[
            _entity("pdfs", facts=f),
            _entity("parser", sublabel="Docling layout model"),
            _entity("ocr", sublabel="bitmap regions only"),
            _entity("chunker", sublabel="sections ≤ 1,200 tokens"),
            _entity("embedder"),
            _entity("vector", facts=f, sublabel=f"{f.chunks} chunks"),
            _entity(
                "retriever",
                status="warning",
                badges=[badge(f"{f.context_tokens} tokens", tone="warning")],
            ),
            _entity("question"),
            _entity("qrels"),
        ],
        links=_base_links(ocr=True),
        flows=sequence(*_ingest_query_flows(f, ocr=True)),
        groups=_groups(ocr=True),
    )


def recap(f: SceneFacts) -> Scene:
    return layout_aware(f)
