"""ViDoRe v3 Industrial: English queries whose gold pages lie inside the pinned document subset."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from lab.lesson_api import DatasetInfo
from lab.lessons.chunking_ocr_ingestion.pages import PageRef
from lab.ports import DatasetFetcher

REVISION = "e26c864724f5dd71a3d7d739272d95637764cee9"
HF_REPO = "vidore/vidore_v3_industrial"

QUERIES_FILE = "queries/test-00000-of-00001.parquet"
QRELS_FILE = "qrels/test-00000-of-00001.parquet"
META_FILE = "documents_metadata/test-00000-of-00001.parquet"
CORPUS_FILES = tuple(f"corpus/test-0000{i}-of-00005.parquet" for i in range(5))

# Base set from spec §2.1 (9 technical orders, 492 pages). The scanned-page extension list is
# filled when `lab datasets lock` runs the deterministic rule; until then the base set is pinned.
BASE_DOC_IDS: tuple[str, ...] = (
    "TO_00-25-172",
    "TO_00-25-172CL-1",
    "TO_00-25-172CL-3",
    "TO_00-25-172CL-4",
    "TO_00-25-172CL-5",
    "AFD-091005-056",
    "AFD-091005-062",
    "TO_00-25-203",
    "TO_34-1-3",
)
BASE_PAGE_COUNTS: dict[str, int] = {
    "TO_00-25-172": 114,
    "TO_00-25-172CL-1": 28,
    "TO_00-25-172CL-3": 68,
    "TO_00-25-172CL-4": 92,
    "TO_00-25-172CL-5": 82,
    "AFD-091005-056": 18,
    "AFD-091005-062": 2,
    "TO_00-25-203": 76,
    "TO_34-1-3": 12,
}

# Extended subset == base until the lock-time rule pins more documents (≤ 900 pages).
SUBSET_DOC_IDS: tuple[str, ...] = BASE_DOC_IDS
SUBSET_PAGES = sum(BASE_PAGE_COUNTS[d] for d in SUBSET_DOC_IDS)
DEFAULT_SAMPLE = 108  # eligible English queries on the base set

PDF_FILES = tuple(f"pdfs/{doc_id}.pdf" for doc_id in SUBSET_DOC_IDS)

INFO = DatasetInfo(
    name="ViDoRe V3: Industrial reports",
    url="https://huggingface.co/datasets/vidore/vidore_v3_industrial",
    license="CC-BY-4.0",
    revision=REVISION,
    subset=(
        f"{len(SUBSET_DOC_IDS)} of 27 technical orders ({SUBSET_PAGES} pages); "
        f"{DEFAULT_SAMPLE} English queries whose relevant pages are all in those documents"
    ),
    redistributable=True,
    hf_repo=HF_REPO,
    files=(QUERIES_FILE, QRELS_FILE, META_FILE, *CORPUS_FILES, *PDF_FILES),
)


class ManualQuery(BaseModel, frozen=True):
    id: str
    stratum: str = ""
    query: str
    query_types: tuple[str, ...] = ()
    gold_pages: frozenset[PageRef] = Field(default_factory=frozenset)


def read_parquet(path: Path, columns: Sequence[str] | None = None) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=list(columns) if columns else None)
    return table.to_pylist()


def corpus_id_mapping(rows: Iterable[Mapping[str, Any]]) -> dict[str, PageRef]:
    """`corpus_id` → PageRef from projected corpus columns."""
    out: dict[str, PageRef] = {}
    for row in rows:
        corpus_id = str(row["corpus_id"])
        out[corpus_id] = PageRef(str(row["doc_id"]), int(row["page_number_in_doc"]))
    return out


def parse_queries(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """English query rows only."""
    out: list[dict[str, Any]] = []
    for row in rows:
        lang = row.get("language") or row.get("lang")
        if lang is not None and str(lang).lower() not in {"en", "english"}:
            continue
        out.append(dict(row))
    return out


def qrels_by_query(rows: Iterable[Mapping[str, Any]]) -> dict[str, list[tuple[str, int]]]:
    grouped: dict[str, list[tuple[str, int]]] = defaultdict(list)
    for row in rows:
        qid = str(row["query_id"])
        grouped[qid].append((str(row["corpus_id"]), int(row["score"])))
    return grouped


def eligible_queries(
    queries: Sequence[Mapping[str, Any]],
    qrels: Mapping[str, Sequence[tuple[str, int]]],
    mapping: Mapping[str, PageRef],
    docs: Sequence[str],
) -> list[ManualQuery]:
    """Queries whose every relevant page (score ≥ 1) lies inside `docs`."""
    allowed = set(docs)
    out: list[ManualQuery] = []
    for row in queries:
        qid = str(row["query_id"])
        rel = qrels.get(qid) or qrels.get(str(int(row["query_id"])) if _is_intish(qid) else qid)
        if not rel:
            # try int/str variants
            rel = qrels.get(str(int(float(qid)))) if qid.replace(".", "", 1).isdigit() else None
        if not rel:
            continue
        pages: set[PageRef] = set()
        ok = True
        for corpus_id, score in rel:
            if score < 1:
                continue
            ref = mapping.get(corpus_id)
            if ref is None or ref.doc_id not in allowed:
                ok = False
                break
            pages.add(ref)
        if not ok or not pages:
            continue
        types = row.get("query_types") or row.get("query_type") or ()
        if isinstance(types, str):
            types = (types,)
        out.append(
            ManualQuery(
                id=qid,
                query=str(row.get("query") or row.get("text") or "").strip(),
                query_types=tuple(str(t) for t in types),
                gold_pages=frozenset(pages),
            )
        )
    return out


def _is_intish(value: str) -> bool:
    try:
        int(value)
        return True
    except ValueError:
        return False


def extend_subset(
    *,
    base_docs: Sequence[str],
    other_docs: Sequence[tuple[str, int, int]],
    # (doc_id, pages, low_text_relevant_pages_gained)
    max_pages: int = 900,
) -> list[str]:
    """Deterministic scanned-page extension (spec §2.1). `other_docs` must already be ranked."""
    chosen = list(base_docs)
    pages = sum(BASE_PAGE_COUNTS.get(d, 0) for d in chosen)
    for doc_id, doc_pages, gained in other_docs:
        if gained < 1:
            continue
        if pages + doc_pages > max_pages:
            continue
        chosen.append(doc_id)
        pages += doc_pages
    return chosen


def rank_extension_candidates(
    candidates: Sequence[tuple[str, int, int]],
) -> list[tuple[str, int, int]]:
    """Rank by low-text relevant pages gained desc, then fewer pages, then doc_id."""
    return sorted(candidates, key=lambda t: (-t[2], t[1], t[0]))


class VidoreSource:
    info = INFO

    async def load(self, fetcher: DatasetFetcher) -> Sequence[ManualQuery]:
        queries = parse_queries(read_parquet(await fetcher.file(INFO, QUERIES_FILE)))
        qrels_rows = read_parquet(await fetcher.file(INFO, QRELS_FILE))
        mapping = await load_corpus_mapping(fetcher)
        return eligible_queries(queries, qrels_by_query(qrels_rows), mapping, SUBSET_DOC_IDS)


async def load_corpus_mapping(fetcher: DatasetFetcher) -> dict[str, PageRef]:
    cols = ("corpus_id", "doc_id", "page_number_in_doc")
    mapping: dict[str, PageRef] = {}
    for name in CORPUS_FILES:
        try:
            path = await fetcher.file(INFO, name)
        except FileNotFoundError:
            # Offline fixture may ship a single projected map.
            continue
        mapping.update(corpus_id_mapping(read_parquet(path, columns=cols)))
    if not mapping:
        path = await fetcher.file(INFO, "corpus_map.parquet")
        mapping.update(corpus_id_mapping(read_parquet(path, columns=cols)))
    return mapping


def pdf_filename(doc_id: str) -> str:
    return f"pdfs/{doc_id}.pdf"
