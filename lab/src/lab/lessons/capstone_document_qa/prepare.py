"""Ingest all 62 candidate papers: both chunk families, evidence maps, calibration thresholds.

Prepared artifacts never depend on the selected samples (EXT-8): the full candidate list and the
validation calibration set come from `pctx.files`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from lab.domain.conversion import Conversion, ConversionMissing, ConvertOptions
from lab.lesson_api import CallEstimate, PrepareContext
from lab.lessons.capstone_document_qa.dataset import (
    INFO,
    TEST_FILE,
    VALIDATION_FILE,
    Paper,
    PaperQuestion,
    candidate_papers,
    full_text_sections,
    papers_from_rows,
    parse_rows,
    read_parquet,
)
from lab.lessons.capstone_document_qa.docling_sections import (
    sections_from_docling,
    sections_from_qasper_full_text,
)
from lab.lessons.capstone_document_qa.documents import DOCLING_OPTS, PYPDF_OPTS, pdf_url
from lab.lessons.capstone_document_qa.evidence import coverage, evidence_chunks
from lab.lessons.capstone_document_qa.scoring import IngestFacts
from lab.lessons.capstone_document_qa.thresholds import best_balanced_threshold, strict_threshold
from lab.ports import KeywordDoc, KeywordIndex, VectorItem, VectorStore
from lab.retrieval.chunking import fixed_windows, section_chunks
from lab.retrieval.tokenize import bm25_tokens

EMBED_DIM = 1024
EMBED_BATCH = 64
EMBED_CONCURRENCY = 4
UPSERT_BATCH = 500
STORE_NAME = "capstone_document_qa_chunks"
FIXED_SIZE = 400
FIXED_OVERLAP = 50
SECTION_MAX = 450
LEG_DEPTH = 30
RRF_K = 60
COVERAGE_FLOOR = 0.85
CAL_ANSWERABLE = 20
CAL_UNANSWERABLE = 20
CAL_SEED = 20261130
# Rough token estimate for prepare embeddings (62 papers x ~3.5k x 2 families + cal).
PREPARE_EMBED_TOKENS = 600_000


def count_tokens(text: str) -> int:
    """Whitespace proxy; TEI `--auto-truncate` covers pairs that still exceed 512."""
    return max(1, len(text.split())) if text.strip() else 0


@dataclass(frozen=True)
class ChunkRec:
    id: str
    paper_id: str
    family: str  # "fixed" | "section"
    text: str
    heading_path: str = ""


@dataclass
class CapstoneResources:
    papers: Mapping[str, Paper]
    questions_by_id: Mapping[str, PaperQuestion]
    chunks: Mapping[str, ChunkRec]
    vectors: VectorStore
    bm25_by_paper: Mapping[str, KeywordIndex]
    evidence_map: Mapping[str, frozenset[str]]  # question_id → section-family chunk ids
    facts: IngestFacts
    calibration_ids: tuple[str, ...] = ()


def _rows_by_id(rows: Sequence[Mapping[str, Any]]) -> dict[str, Mapping[str, Any]]:
    return {str(r.get("id") or "").strip(): r for r in rows if str(r.get("id") or "").strip()}


async def _convert(
    pctx: PrepareContext, paper_id: str, options: ConvertOptions, *, data: bytes | None = None
) -> Conversion:
    if pctx.converter is None:
        raise ConversionMissing(
            f"no converter for {paper_id}; run `make ocr-up && lab convert capstone-document-qa`"
        )
    payload = data if data is not None else b""
    filename = pdf_url(paper_id)
    if not payload:
        # Prefer the locked HTTP file when present; FakeConverter tests pass data via cache key.
        try:
            from lab.lessons.capstone_document_qa.dataset import ARXIV_INFO

            path = await pctx.files.file(ARXIV_INFO, filename)
            payload = path.read_bytes()
        except FileNotFoundError as exc:
            raise ConversionMissing(
                f"PDF for {paper_id} not cached; run `lab datasets fetch capstone-document-qa`"
            ) from exc
    return await pctx.converter.convert(payload, filename=filename, options=options)


def _fixed_chunks(paper_id: str, text: str) -> list[ChunkRec]:
    windows = fixed_windows(text, count_tokens, size=FIXED_SIZE, overlap=FIXED_OVERLAP)
    return [
        ChunkRec(id=f"fixed:{paper_id}:{i}", paper_id=paper_id, family="fixed", text=w)
        for i, w in enumerate(windows)
    ]


def _section_chunks_from_sections(paper_id: str, sections: Sequence[Any]) -> list[ChunkRec]:
    pairs = section_chunks(sections, count_tokens, max_tokens=SECTION_MAX)
    return [
        ChunkRec(
            id=f"section:{paper_id}:{i}",
            paper_id=paper_id,
            family="section",
            text=text,
            heading_path=" > ".join(path),
        )
        for i, (text, path) in enumerate(pairs)
    ]


def _calibration_sample(
    questions: Sequence[PaperQuestion], *, seed: int = CAL_SEED
) -> list[PaperQuestion]:
    """Round-robin seeded pick of ≤20 answerable + ≤20 unanswerable over ≤20 papers."""
    import random

    rng = random.Random(seed)
    by_paper: dict[str, list[PaperQuestion]] = {}
    for q in questions:
        by_paper.setdefault(q.paper_id, []).append(q)
    papers = sorted(by_paper)
    rng.shuffle(papers)
    papers = papers[:20]
    answerable: list[PaperQuestion] = []
    unanswerable: list[PaperQuestion] = []
    for pid in papers:
        for q in by_paper[pid]:
            if q.stratum == "answerable" and len(answerable) < CAL_ANSWERABLE:
                answerable.append(q)
            elif q.stratum == "unanswerable" and len(unanswerable) < CAL_UNANSWERABLE:
                unanswerable.append(q)
    return answerable + unanswerable


async def _embed_texts(pctx: PrepareContext, texts: Sequence[str]) -> np.ndarray[Any, Any]:
    embedder = pctx.embedder
    if embedder is None:
        raise RuntimeError("capstone-document-qa needs the 'embedder' role")
    if not texts:
        return np.zeros((0, EMBED_DIM), dtype=np.float32)
    gate = asyncio.Semaphore(EMBED_CONCURRENCY)

    async def batch(start: int) -> tuple[tuple[float, ...], ...]:
        async with gate:
            return (await embedder.embed(texts[start : start + EMBED_BATCH])).vectors

    parts = await asyncio.gather(*(batch(i) for i in range(0, len(texts), EMBED_BATCH)))
    return np.asarray([v for part in parts for v in part], dtype=np.float32)


async def _max_rerank(pctx: PrepareContext, question: str, candidates: Sequence[ChunkRec]) -> float:
    if pctx.reranker is None or not candidates:
        return 0.0
    top_n = min(5, len(candidates))
    result = await pctx.reranker.rerank(question, [c.text for c in candidates], top_n=top_n)
    return max((item.score for item in result.items), default=0.0)


async def prepare(pctx: PrepareContext, _samples: Sequence[PaperQuestion]) -> CapstoneResources:
    test_rows = read_parquet(await pctx.files.file(INFO, TEST_FILE))
    val_rows = read_parquet(await pctx.files.file(INFO, VALIDATION_FILE))
    test_by_id = _rows_by_id(test_rows)
    all_questions = parse_rows(test_rows)
    paper_ids = candidate_papers(all_questions)
    corpus_questions = [q for q in all_questions if q.paper_id in set(paper_ids)]
    papers = {p.paper_id: p for p in papers_from_rows(test_rows) if p.paper_id in set(paper_ids)}

    fixed: list[ChunkRec] = []
    section: list[ChunkRec] = []
    pypdf_engine = ""
    docling_engine = ""
    used_fallback = False

    for paper_id in paper_ids:
        pypdf = await _convert(pctx, paper_id, PYPDF_OPTS)
        pypdf_engine = pypdf.engine
        fixed.extend(_fixed_chunks(paper_id, "\n\n".join(pypdf.text_by_page)))

        try:
            docling = await _convert(pctx, paper_id, DOCLING_OPTS)
            docling_engine = docling.engine
            doc = docling.document if isinstance(docling.document, dict) else {}
            secs = sections_from_docling(doc)
        except ConversionMissing:
            # Offline fixtures may only ship full_text; treat as fallback path.
            secs = []
            used_fallback = True
        if not secs:
            row = test_by_id.get(paper_id, {})
            secs = sections_from_qasper_full_text(full_text_sections(row))
            used_fallback = True
        section.extend(_section_chunks_from_sections(paper_id, secs))

    # Evidence map over section family; maybe fall back to full_text for all papers.
    section_by_paper: dict[str, list[ChunkRec]] = {}
    for c in section:
        section_by_paper.setdefault(c.paper_id, []).append(c)
    evidence_map: dict[str, frozenset[str]] = {}
    for q in corpus_questions:
        if q.stratum != "answerable":
            evidence_map[q.id] = frozenset()
            continue
        chunks = {c.id: c.text for c in section_by_paper.get(q.paper_id, [])}
        evidence_map[q.id] = evidence_chunks(q, chunks)
    cov = coverage([q for q in corpus_questions if q.stratum == "answerable"], evidence_map)

    if cov < COVERAGE_FLOOR:
        used_fallback = True
        section = []
        for paper_id in paper_ids:
            row = test_by_id.get(paper_id, {})
            secs = sections_from_qasper_full_text(full_text_sections(row))
            section.extend(_section_chunks_from_sections(paper_id, secs))
        section_by_paper = {}
        for c in section:
            section_by_paper.setdefault(c.paper_id, []).append(c)
        evidence_map = {}
        for q in corpus_questions:
            if q.stratum != "answerable":
                evidence_map[q.id] = frozenset()
                continue
            chunks = {c.id: c.text for c in section_by_paper.get(q.paper_id, [])}
            evidence_map[q.id] = evidence_chunks(q, chunks)
        cov = coverage([q for q in corpus_questions if q.stratum == "answerable"], evidence_map)

    all_chunks = fixed + section
    vectors_np = await _embed_texts(pctx, [c.text for c in all_chunks])
    store = pctx.vector_store(STORE_NAME, EMBED_DIM, exact=True)
    items = [
        VectorItem(
            id=c.id,
            vector=vectors_np[i].tolist(),
            text=c.text,
            metadata={"paper_id": c.paper_id, "family": c.family, "heading_path": c.heading_path},
        )
        for i, c in enumerate(all_chunks)
    ]
    for start in range(0, len(items), UPSERT_BATCH):
        await store.upsert(items[start : start + UPSERT_BATCH])

    bm25_by_paper: dict[str, KeywordIndex] = {}
    for paper_id, chunk_list in section_by_paper.items():
        index = pctx.keyword_index(tokenizer=bm25_tokens)
        index.add([KeywordDoc(id=c.id, text=c.text) for c in chunk_list])
        bm25_by_paper[paper_id] = index

    # Calibration on validation split (prepare spend; no LLM).
    val_questions = [q for q in parse_rows(val_rows) if q.paper_id in set(paper_ids) or True]
    # Prefer validation questions whose papers we ingested; else any validation paper text.
    cal = _calibration_sample(val_questions)
    cal_scores: list[float] = []
    cal_labels: list[bool] = []
    for q in cal:
        # Build a temporary section index from validation full_text when paper not in corpus.
        candidates = section_by_paper.get(q.paper_id, [])[:LEG_DEPTH]
        if not candidates:
            row = _rows_by_id(val_rows).get(q.paper_id, {})
            secs = sections_from_qasper_full_text(full_text_sections(row))
            candidates = _section_chunks_from_sections(q.paper_id, secs)[:LEG_DEPTH]
        # Embed + vector search filtered when we have vectors for this paper; else use text list.
        if q.paper_id in section_by_paper and pctx.embedder is not None:
            [qv] = (await pctx.embedder.embed([q.question])).vectors
            hits = await store.search(
                qv, LEG_DEPTH, where={"paper_id": q.paper_id, "family": "section"}
            )
            by_id = {c.id: c for c in section_by_paper[q.paper_id]}
            candidates = [by_id[h.id] for h in hits if h.id in by_id] or candidates
        score = await _max_rerank(pctx, q.question, candidates)
        cal_scores.append(score)
        cal_labels.append(q.stratum == "answerable")

    if cal_scores:
        tau = best_balanced_threshold(cal_scores, cal_labels)
        tau_strict = strict_threshold(cal_scores, cal_labels, min_unanswerable_recall=0.9)
    else:
        tau, tau_strict = 0.0, 0.0

    facts = IngestFacts(
        papers=len(paper_ids),
        coverage=round(cov, 6),
        fixed_chunks=len(fixed),
        section_chunks=len(section),
        tau=round(tau, 6),
        tau_strict=round(tau_strict, 6),
        pypdf_engine=pypdf_engine,
        docling_engine=docling_engine or "qasper-full-text",
        used_full_text_fallback=used_fallback,
    )
    # Persist facts for offline inspection.
    pctx.artifacts.path("facts.json").write_text(facts.model_dump_json(indent=2) + "\n")

    return CapstoneResources(
        papers=papers,
        questions_by_id={q.id: q for q in corpus_questions},
        chunks={c.id: c for c in all_chunks},
        vectors=store,
        bm25_by_paper=bm25_by_paper,
        evidence_map=evidence_map,
        facts=facts,
        calibration_ids=tuple(q.id for q in cal),
    )


def prepare_estimate() -> Sequence[CallEstimate]:
    return [CallEstimate(PREPARE_EMBED_TOKENS, 0, role="embedder")]
