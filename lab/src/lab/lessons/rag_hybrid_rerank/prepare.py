"""Index the corpus once: embeddings into an exact pgvector store, BM25 in process.

The corpus comes from every test question in the pinned files (`pctx.files`), never from the
selected samples, so the cached embeddings do not depend on `--sample`. Embeddings are cached
per embedder: a run checks one fresh vector against each cached set and reuses the set it
matches, so fake (hash) embeddings never overwrite the live ones.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from lab.lesson_api import CallEstimate, PrepareContext
from lab.lessons.rag_hybrid_rerank.dataset import BioAsqSample, Passage, load_corpus
from lab.lessons.rag_hybrid_rerank.text import bm25_tokens, document_frequencies
from lab.ports import VectorItem, VectorStore

EMBED_DIM = 1024
EMBED_BATCH = 64
EMBED_CONCURRENCY = 4
UPSERT_BATCH = 500
STORE_NAME = "rag_hybrid_rerank_passages"
BM25_K1, BM25_B = 1.2, 0.75
MATCH_COSINE = 0.999
# Token estimate for the corpus embedding (Qwen3 tokenizer on PubMed abstracts).
CORPUS_TOKENS_ESTIMATE = 6_080 * 450


@dataclass(frozen=True)
class Bm25:
    index: Any  # rank_bm25.BM25Okapi
    pmids: tuple[int, ...]  # document order of the index

    def search(self, question: str, k: int) -> list[int]:
        scores = np.asarray(self.index.get_scores(bm25_tokens(question)), dtype=float)
        order = np.lexsort((np.asarray(self.pmids), -scores))
        return [self.pmids[i] for i in order[:k]]


@dataclass(frozen=True)
class RagResources:
    passages: Mapping[int, Passage]
    vectors: VectorStore
    bm25: Bm25
    df: Mapping[str, int]

    @property
    def corpus_size(self) -> int:
        return len(self.passages)


def _cosine(a: np.ndarray[Any, Any], b: np.ndarray[Any, Any]) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(a @ b) / denom


def _cached_vectors(
    directory: Path, ids: np.ndarray[Any, Any], probe: np.ndarray[Any, Any]
) -> np.ndarray[Any, Any] | None:
    for path in sorted(directory.glob("embeddings-*.npz")):
        with np.load(path) as data:
            if (
                np.array_equal(data["ids"], ids)
                and _cosine(data["vectors"][0], probe) > MATCH_COSINE
            ):
                return np.asarray(data["vectors"], dtype=np.float32)
    return None


async def _embed_corpus(pctx: PrepareContext, texts: Sequence[str]) -> np.ndarray[Any, Any]:
    embedder = pctx.embedder
    if embedder is None:
        raise RuntimeError("rag-hybrid-rerank needs the 'embedder' role")
    gate = asyncio.Semaphore(EMBED_CONCURRENCY)

    async def batch(start: int) -> tuple[tuple[float, ...], ...]:
        async with gate:
            return (await embedder.embed(texts[start : start + EMBED_BATCH])).vectors

    parts = await asyncio.gather(*(batch(i) for i in range(0, len(texts), EMBED_BATCH)))
    return np.asarray([v for part in parts for v in part], dtype=np.float32)


async def corpus_vectors(pctx: PrepareContext, corpus: Sequence[Passage]) -> np.ndarray[Any, Any]:
    embedder = pctx.embedder
    if embedder is None:
        raise RuntimeError("rag-hybrid-rerank needs the 'embedder' role")
    ids = np.asarray([p.pmid for p in corpus], dtype=np.int64)
    probe = np.asarray((await embedder.embed([corpus[0].text])).vectors[0], dtype=np.float32)
    directory = pctx.artifacts.path("embeddings").parent
    cached = _cached_vectors(directory, ids, probe)
    if cached is not None:
        return cached
    vectors = await _embed_corpus(pctx, [p.text for p in corpus])
    key = hashlib.sha256(ids.tobytes() + np.round(probe, 2).tobytes()).hexdigest()[:12]
    np.savez(directory / f"embeddings-{key}.npz", ids=ids, vectors=vectors)
    return vectors


async def prepare(pctx: PrepareContext, _samples: Sequence[BioAsqSample]) -> RagResources:
    from rank_bm25 import BM25Okapi

    _, corpus = await load_corpus(pctx.files)
    vectors = await corpus_vectors(pctx, corpus)
    store = pctx.vector_store(STORE_NAME, EMBED_DIM, exact=True)
    items = [
        VectorItem(id=str(p.pmid), vector=vectors[i].tolist(), text=p.text)
        for i, p in enumerate(corpus)
    ]
    for start in range(0, len(items), UPSERT_BATCH):
        await store.upsert(items[start : start + UPSERT_BATCH])
    tokens = [bm25_tokens(p.text) for p in corpus]
    return RagResources(
        passages={p.pmid: p for p in corpus},
        vectors=store,
        bm25=Bm25(BM25Okapi(tokens, k1=BM25_K1, b=BM25_B), tuple(p.pmid for p in corpus)),
        df=document_frequencies(tokens),
    )


def prepare_estimate() -> Sequence[CallEstimate]:
    return [CallEstimate(CORPUS_TOKENS_ESTIMATE, 0, role="embedder")]
