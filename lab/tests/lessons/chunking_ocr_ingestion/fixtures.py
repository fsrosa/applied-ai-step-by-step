"""Committed ViDoRe fixture slice and synthetic LessonResults that satisfy claims C1-C6."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.chunking_ocr_ingestion.metrics import METRICS
from lab.lessons.chunking_ocr_ingestion.scoring import IngestFacts
from tests.builders import call, manifest

FIXTURES = Path(__file__).parents[2] / "fixtures"
DATASET_DIR = FIXTURES / "datasets" / "chunking-ocr-ingestion"

METRIC_DEFS = [spec.definition for spec in METRICS]

VARIANT_FACTS: dict[str, IngestFacts] = {
    "text_layer_fixed": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=0,
        chunks=2_100,
        mean_chunk_tokens=380.0,
        header_chunk_share=0.72,
        docs=9,
        ingest_ms_per_page=28.0,
    ),
    "ocr_fallback_fixed": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=123,
        chunks=2_180,
        mean_chunk_tokens=385.0,
        header_chunk_share=0.70,
        docs=9,
        ingest_ms_per_page=420.0,
    ),
    "ocr_all_fixed": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=492,
        chunks=2_200,
        mean_chunk_tokens=390.0,
        cer_ocr_vs_text_layer=0.045,
        header_chunk_share=0.68,
        docs=9,
        ingest_ms_per_page=1_500.0,
    ),
    "recursive_overlap": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=123,
        chunks=2_520,
        mean_chunk_tokens=360.0,
        header_chunk_share=0.55,
        docs=9,
        ingest_ms_per_page=430.0,
    ),
    "layout_sections": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=0,
        chunks=1_800,
        mean_chunk_tokens=320.0,
        header_chunk_share=0.0,
        docs=9,
        ingest_ms_per_page=900.0,
    ),
    "layout_large": IngestFacts(
        pages_total=492,
        pages_low_text=123,
        pages_ocr=0,
        chunks=900,
        mean_chunk_tokens=900.0,
        header_chunk_share=0.0,
        docs=9,
        ingest_ms_per_page=920.0,
    ),
}

# Shaped like the live ViDoRe run: gold pages already indexed from the text layer;
# OCR fallback buys no coverage; layout_sections wins recall; larger sections cost context.
VARIANT_METRICS: dict[str, dict[str, float]] = {
    "text_layer_fixed": {
        "recall_at_5": 0.38,
        "mrr": 0.59,
        "gold_pages_indexed": 1.0,
        "context_tokens": 1_990,
        "ingest_ms_per_page": 28.0,
    },
    "ocr_fallback_fixed": {
        "recall_at_5": 0.39,
        "mrr": 0.60,
        "gold_pages_indexed": 1.0,
        "context_tokens": 1_990,
        "ingest_ms_per_page": 420.0,
    },
    "ocr_all_fixed": {
        "recall_at_5": 0.34,
        "mrr": 0.57,
        "gold_pages_indexed": 1.0,
        "context_tokens": 1_990,
        "ingest_ms_per_page": 1_500.0,
    },
    "recursive_overlap": {
        "recall_at_5": 0.17,
        "mrr": 0.36,
        "gold_pages_indexed": 0.92,
        "context_tokens": 1_870,
        "ingest_ms_per_page": 430.0,
    },
    "layout_sections": {
        "recall_at_5": 0.43,
        "mrr": 0.57,
        "gold_pages_indexed": 1.0,
        "context_tokens": 1_210,
        "ingest_ms_per_page": 900.0,
    },
    "layout_large": {
        "recall_at_5": 0.43,
        "mrr": 0.53,
        "gold_pages_indexed": 1.0,
        "context_tokens": 1_350,
        "ingest_ms_per_page": 920.0,
    },
}


class FixtureFiles:
    def __init__(self) -> None:
        self._map = {
            "queries/test-00000-of-00001.parquet": DATASET_DIR / "queries.parquet",
            "qrels/test-00000-of-00001.parquet": DATASET_DIR / "qrels.parquet",
            "corpus_map.parquet": DATASET_DIR / "corpus_map.parquet",
            "pdfs/AFD-091005-062.pdf": DATASET_DIR / "AFD-091005-062.pdf",
        }

    async def file(self, info: Any, filename: str) -> Path:
        path = self._map.get(filename)
        if path is None or not path.exists():
            raise FileNotFoundError(filename)
        return path


def _record(
    sample_id: str,
    *,
    metrics: dict[str, float],
    facts: IngestFacts,
    query: str = "What are the grounding requirements before fuel transfer?",
    pages_top5: list[str] | None = None,
    top_text: str = "Fuel servicing > Safety\nObserve all grounding requirements.",
    heading_path: str = "Fuel servicing > Safety",
    engines: list[str] | None = None,
) -> SampleRecord:
    pages = pages_top5 or ["AFD-091005-062:0"]
    out = {
        "chunk_ids": ["c0", "c1"],
        "chunk_pages_top10": [[p] for p in pages] + [["AFD-091005-062:1"]],
        "pages_top5": pages,
        "tokens_top5": int(metrics["context_tokens"]),
        "rank_first_gold": 1,
        "facts": facts.model_dump(),
        "engines": engines or ["pypdf 5.0", "docling-serve 1.40.0 / RapidOCR"],
        "gold_pages_indexed": metrics["gold_pages_indexed"],
        "query": query,
        "top_text": top_text,
        "heading_path": heading_path,
    }
    scores = {
        **metrics,
        "pages_total": float(facts.pages_total),
        "pages_low_text": float(facts.pages_low_text),
        "pages_ocr": float(facts.pages_ocr),
        "chunks": float(facts.chunks),
        "mean_chunk_tokens": float(facts.mean_chunk_tokens),
        "cer_ocr_vs_text_layer": facts.cer_ocr_vs_text_layer,
        "header_chunk_share": float(facts.header_chunk_share),
        "docs": float(facts.docs),
    }
    return SampleRecord.model_validate(
        {
            "sample_id": sample_id,
            "stratum": "",
            "status": "ok",
            "scores": scores,
            "calls": [
                call(
                    role="embedder",
                    alias="embed",
                    model="qwen3-embedding-8b",
                    kind="embed",
                    prompt=30,
                    completion=0,
                    latency_ms=40.0,
                    ttft_ms=None,
                )
            ],
            "wall_ms": 50.0,
            "output": out,
        }
    )


def recorded_results() -> LessonResults:
    variants: dict[str, VariantResult] = {}
    for vid, metrics in VARIANT_METRICS.items():
        facts = VARIANT_FACTS[vid]
        records = [
            _record("1", metrics=metrics, facts=facts),
            _record(
                "2",
                metrics=metrics,
                facts=facts,
                query="How do you connect the bonding cable?",
                pages_top5=["AFD-091005-062:0", "AFD-091005-062:1"],
            ),
        ]
        variants[vid] = VariantResult(
            variant_id=vid,
            sample_size=len(records),
            metrics=dict(metrics),
            records=records,
            manifest=manifest(
                lesson_id="chunking-ocr-ingestion",
                variant_id=vid,
                roles={"embedder": "embed"},
                upstreams={"embed": "qwen3-embedding-8b"},
                sample_ids=[r.sample_id for r in records],
            ),
            diagnostics={},
            trace_url=None,
        )
    return LessonResults(
        lesson_id="chunking-ocr-ingestion",
        metrics=METRIC_DEFS,
        variants=variants,
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="embedder", name="qwen3-embedding-8b"),
                ModelRef(role="converter", name="docling-serve 1.40.0 / RapidOCR"),
                ModelRef(role="converter", name="pypdf 5.0"),
            ],
            datasets=[
                DatasetRef(
                    name="ViDoRe V3: Industrial reports",
                    url="https://huggingface.co/datasets/vidore/vidore_v3_industrial",
                    license="CC-BY-4.0",
                    revision="e26c864724f5dd71a3d7d739272d95637764cee9",
                    subset="9 of 27 technical orders (492 pages); 108 English queries",
                    sample_size=2,
                )
            ],
            notes=(
                "Underlying documents: DISTRIBUTION STATEMENT A. OCR threshold 200 characters."
                " Tokenizer o200k_base. Ingest timings from lab convert on CPU."
            ),
        ),
    )
