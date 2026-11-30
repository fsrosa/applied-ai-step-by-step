"""Offline checks that do not need Docling or the network."""

from __future__ import annotations

import json

import pytest

from lab.adapters.converters import FakeConverter
from lab.domain.conversion import Conversion, ConvertOptions
from lab.lessons.chunking_ocr_ingestion.chunkers import section_chunks_from_layout
from lab.lessons.chunking_ocr_ingestion.dataset import ManualQuery
from lab.lessons.chunking_ocr_ingestion.docling_model import to_items
from lab.lessons.chunking_ocr_ingestion.pages import PageRef
from lab.lessons.chunking_ocr_ingestion.scoring import IngestFacts, IngestOutput, score
from tests.lessons.chunking_ocr_ingestion.fixtures import DATASET_DIR

DOCLING_JSON = DATASET_DIR / "docling" / "AFD-091005-062.json"


def _count(text: str) -> int:
    return len(text.split()) or (1 if text else 0)


def test_recorded_docling_json_chunks_offline() -> None:
    doc = json.loads(DOCLING_JSON.read_text(encoding="utf-8"))
    items = to_items(doc, doc_id="AFD-091005-062")
    chunks = section_chunks_from_layout(items, _count, max_tokens=80)
    assert chunks
    assert all(isinstance(c.tokens, int) for c in chunks)


@pytest.mark.asyncio
async def test_fake_converter_serves_fixture_without_network() -> None:
    doc = json.loads(DOCLING_JSON.read_text(encoding="utf-8"))
    conversion = Conversion(
        document=doc,
        text_by_page=["page one text " * 20, "Fig."],
        pages=2,
        elapsed_ms=12.0,
        engine="fake-docling",
    )
    fake = FakeConverter(fixtures={"AFD-091005-062.pdf": conversion})
    result = await fake.convert(
        b"%PDF", filename="AFD-091005-062.pdf", options=ConvertOptions(ocr="auto")
    )
    assert result.engine == "fake-docling"
    assert result.pages == 2


def test_score_is_pure_offline() -> None:
    sample = ManualQuery(
        id="1",
        query="grounding?",
        gold_pages=frozenset({PageRef("AFD-091005-062", 0)}),
    )
    out = IngestOutput(
        pages_top5=["AFD-091005-062:0"],
        chunk_pages_top10=[["AFD-091005-062:0"]],
        tokens_top5=100,
        rank_first_gold=1,
        facts=IngestFacts(pages_total=2, pages_ocr=1, docs=1, ingest_ms_per_page=10.0),
        gold_pages_indexed=1.0,
    )
    scores = score(sample, out)
    assert scores["recall_at_5"] == 1.0
