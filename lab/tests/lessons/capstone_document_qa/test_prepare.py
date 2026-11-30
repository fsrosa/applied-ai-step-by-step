"""Prepare with FakeConverter fixtures; artifacts ignore the selection."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lab.adapters.bm25_index import Bm25Index
from lab.adapters.converters import CachedConverter, FakeConverter
from lab.adapters.fake_gateway import FakeReranker, HashEmbedder
from lab.adapters.memory_store import InMemoryVectorStore
from lab.domain.conversion import Conversion, ConversionMissing
from lab.domain.types import EmbedResult, RerankResult
from lab.lessons.capstone_document_qa.dataset import PaperQuestion
from lab.lessons.capstone_document_qa.documents import DOCLING_OPTS, pdf_url
from lab.lessons.capstone_document_qa.prepare import prepare
from lab.orchestration.context import ArtifactCache
from lab.retrieval.tokenize import bm25_tokens
from tests.lessons.capstone_document_qa.fixtures import (
    FixtureFiles,
    fixture_docling_conversion,
    fixture_pypdf_conversion,
    fixture_questions,
)

UPSTREAMS = {
    "embed": "qwen3-embedding-8b",
    "rerank": "BAAI/bge-reranker-base",
}


class _Embed:
    def __init__(self) -> None:
        self._inner = HashEmbedder(UPSTREAMS)

    async def embed(self, texts: list[str], *, role: str = "embedder") -> EmbedResult:
        return await self._inner.embed(texts, alias="embed")


class _Rerank:
    def __init__(self) -> None:
        self._inner = FakeReranker(UPSTREAMS)

    async def rerank(
        self, query: str, docs: list[str], top_n: int, *, role: str = "reranker"
    ) -> RerankResult:
        return await self._inner.rerank(query, docs, top_n, alias="rerank")


class _PrepareCtx:
    def __init__(self, tmp_path: Path, converter: CachedConverter) -> None:
        self.files = FixtureFiles()
        self.converter = converter
        self.embedder = _Embed()
        self.reranker = _Rerank()
        self.artifacts = ArtifactCache(tmp_path / "artifacts")
        self.roles = {"embedder": "embed", "reranker": "rerank"}
        self.llm = None
        self.clock = None
        self.postgres_url = None
        self.prompts = None

    def vector_store(self, name: str, dim: int, *, exact: bool = False) -> InMemoryVectorStore:
        return InMemoryVectorStore(dim)

    def keyword_index(
        self,
        *,
        k1: float = 1.5,
        b: float = 0.75,
        tokenizer: Any = None,
    ) -> Bm25Index:
        return Bm25Index(k1=k1, b=b, tokenizer=tokenizer or bm25_tokens)


def _cached(tmp_path: Path) -> CachedConverter:
    pypdf = fixture_pypdf_conversion()
    docling = fixture_docling_conversion()
    # Same fixture content for both papers (enough for offline prepare).
    fixtures: dict[str, Conversion] = {}
    for paper_id in ("1909.00025", "1706.03762"):
        fixtures[pdf_url(paper_id)] = docling
    fake_docling = FakeConverter(fixtures=fixtures, default=docling, engine_id="fake-docling")
    fake_pypdf = FakeConverter(
        fixtures={pdf_url(pid): pypdf for pid in ("1909.00025", "1706.03762")},
        default=pypdf,
        engine_id="fake-pypdf",
    )
    return CachedConverter(
        tmp_path / "conversions",
        {"docling": fake_docling, "pypdf": fake_pypdf},
        lesson_id="capstone-document-qa",
    )


@pytest.mark.asyncio
async def test_prepare_with_fake_converter_builds_both_families(tmp_path: Path) -> None:
    # Seed PDF bytes so prepare can read them via FixtureFiles — use a sidecar map.
    class Files(FixtureFiles):
        async def file(self, info: Any, filename: str) -> Path:
            if filename.startswith("https://arxiv.org/"):
                path = tmp_path / Path(filename).name
                path.write_bytes(b"%PDF-1.4 fixture")
                return path
            return await super().file(info, filename)

    ctx = _PrepareCtx(tmp_path, _cached(tmp_path))
    ctx.files = Files()
    questions = fixture_questions()
    res = await prepare(ctx, questions[:2])
    assert res.facts.papers == 2
    assert res.facts.fixed_chunks > 0
    assert res.facts.section_chunks > 0
    assert res.facts.coverage >= 0.0
    assert "1909.00025" in res.papers


@pytest.mark.asyncio
async def test_prepare_artifacts_do_not_depend_on_the_selection(tmp_path: Path) -> None:
    class Files(FixtureFiles):
        async def file(self, info: Any, filename: str) -> Path:
            if filename.startswith("https://arxiv.org/"):
                path = tmp_path / Path(filename).name
                if not path.exists():
                    path.write_bytes(b"%PDF-1.4 fixture")
                return path
            return await super().file(info, filename)

    questions = fixture_questions()
    ctx_a = _PrepareCtx(tmp_path / "a", _cached(tmp_path / "a"))
    ctx_a.files = Files()
    ctx_b = _PrepareCtx(tmp_path / "b", _cached(tmp_path / "b"))
    ctx_b.files = Files()

    res_a = await prepare(ctx_a, questions[:1])
    res_b = await prepare(ctx_b, questions)
    assert res_a.facts.papers == res_b.facts.papers == 2
    assert res_a.facts.fixed_chunks == res_b.facts.fixed_chunks
    assert res_a.facts.section_chunks == res_b.facts.section_chunks
    assert set(res_a.calibration_ids) == set(res_b.calibration_ids)


@pytest.mark.asyncio
async def test_missing_conversion_names_lab_convert() -> None:
    cached = CachedConverter(
        Path("/tmp/no-cache-capstone"),
        {"docling": None, "pypdf": None},
        lesson_id="capstone-document-qa",
    )
    with pytest.raises(ConversionMissing, match="lab convert capstone-document-qa"):
        await cached.convert(
            b"%PDF",
            filename=pdf_url("1909.00025"),
            options=DOCLING_OPTS,
        )


def test_fixture_questions_parse() -> None:
    qs = fixture_questions()
    assert {q.stratum for q in qs} == {"answerable", "unanswerable"}
    assert all(isinstance(q, PaperQuestion) for q in qs)
