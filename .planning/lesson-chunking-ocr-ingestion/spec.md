---
state: confirmed
complexity: medium
ticket: N/A
branch: main
lesson_id: chunking-ocr-ingestion
---

# Specification: Lesson `chunking-ocr-ingestion` — Chunking and document ingestion with OCR

Inputs: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding: `embed` = `qwen3-embedding-8b`, 1024 dims, on OpenCode Go; US$ 0.50 per lesson; Docling profile `ocr`; more scanned pages for this lesson), `.planning/lesson-contract/spec.md` + `contract/src/lesson_contract/`, `.planning/lab/spec.md`, `.planning/infra/spec.md`, `.planning/lab-extensions/spec.md` (EXT ids), `.planning/infra-extensions/spec.md` (INF ids).

## 1. Summary & Goals

**Problem.** A maintenance team needs to search a set of US Air Force technical orders: long PDF manuals (fuel servicing procedures, checklists, safety guidance) where a quarter of the pages carry almost no extractable text: diagrams, scanned inserts, tables saved as images. Each page also repeats running headers, and procedures are numbered step lists that a naive splitter cuts in half. The lesson measures how **ingestion choices** (text extraction, OCR policy, chunking strategy, chunk size) change **retrieval recall** and **ingestion cost**, with the retriever held fixed (qwen3-embedding-8b + pgvector, top-k).

Steps:
1. text layer + fixed 400-token windows (problem),
2. what the text layer misses (problem, same measurement + ingestion facts),
3. OCR fallback only on pages with almost no text (technique),
4. OCR every page, as if the archive were scanned (tradeoff),
5. recursive, structure-first splitting with overlap (technique),
6. layout-aware section chunks from a layout model (technique),
7. larger sections: recall vs context size (tradeoff),
8. recap.

Goals:
- Retrieval quality measured at **page level** against human-verified relevant pages (ViDoRe v3 qrels), so chunking strategies with different chunk boundaries are comparable.
- Ingestion cost made visible: **ingest time per page** (OCR and layout analysis run on CPU) and **context tokens per query** (what the generator would pay).
- No LLM in this lesson: costs are embeddings only (≈ US$ 0.02), far inside the cap. Retrieval is held constant on purpose; hybrid search and reranking belong to `rag-hybrid-rerank`.
- Independent: own problem (technical manuals), own dataset (ViDoRe v3 Industrial). Not BioASQ, not Qasper.

Non-goals: answer generation, VLM/ColPali page-image retrieval, table QA, OCR model training, multi-language OCR.

## 2. Dataset

| Field | Value |
|---|---|
| Name (provenance) | `ViDoRe V3: Industrial reports` |
| URL | https://huggingface.co/datasets/vidore/vidore_v3_industrial |
| License | **CC-BY-4.0** (HF card metadata, verified 2026-11-30). Not gated. Underlying documents: US Air Force technical orders marked *"DISTRIBUTION STATEMENT A: approved for public release; distribution is unlimited"* (per-document `license` field in `documents_metadata`); recorded in `provenance.notes`. Benchmark paper: arXiv 2601.08620. |
| Revision pin | `e26c864724f5dd71a3d7d739272d95637764cee9` |
| Configs used | `queries` (1,698 rows = 283 queries × 6 languages; **English only**: 283), `qrels` (9,684 rows: `query_id, corpus_id, score ∈ {1,2}`), `corpus` (5,244 pages: `corpus_id, doc_id, page_number_in_doc` (0-based), plus `image`/`markdown` which this lesson does **not** use), `documents_metadata` (27 docs), `pdfs/*.pdf` (original files). |
| File sha256 (measured 2026-11-30) | `queries/test-00000-of-00001.parquet` `145df0eef4d41bbd80cb9678c63dd2c771094342b01220a814a565e17cfe8f27`; `qrels/test-00000-of-00001.parquet` `ff55eb5407d934dc63d33f98f12ee0976cc7a74509eeed88459aa9b5a66deddd`; `documents_metadata/test-00000-of-00001.parquet` `8c1722e988fe54448f7c23d09f7a96f6e8b7bc40da825ab6c5c15011a5b2d117`; corpus shards `corpus/test-0000{0..4}-of-00005.parquet` (2.05 GB total) = LFS sha256 `e3919b54eebd5630f4be6b7b6941b7ed01c867880867c5c52bd7a06e6837e948`, `970a313b8a734f1bdb5bbe0226717cd439b34ed55f74f57327512a8fb9fd9bdc`, `d0686b7b33540fa183b7f2ea49a130f091919d34f36ae4c8ce5405901541689c`, `f605c58988c752cc11db62d19703f45bcab206d8c10b828aeec00a4e4723ed28`, `d7637e3a5c6c2240211bcfc862af95f75c909730fb2c162829d8de66f71dbdac`. PDFs: see §2.1. |
| `redistributable` | `True` (CC BY 4.0; public-release government documents). Fixture: `AFD-091005-062.pdf` (2 pages, 16 KB) + its queries/qrels rows, with `ATTRIBUTION.md`. |

Why this dataset: real PDFs (not only page renders), human-verified page-level relevance with bounding boxes, reference answers (unused here), technical domain where structure matters (numbered procedures, warnings, tables), and a measured mix of born-digital text and image-only pages.

### 2.1 Subset (deterministic, no random sampling)

**Base set.** Nine documents, chosen because they are dense in single-document queries and small enough to OCR on CPU:

| doc_id | pages | sha256 (pdf) |
|---|---|---|
| `TO_00-25-172` | 114 | `9ccaceebb01eb660c7cc2198a162c415a40c6fe6a7f57a8fa4861e3d2cf63139` |
| `TO_00-25-172CL-1` | 28 | `e0a62ae5e76597cad9aa4f76ced71d5e10e5400b2ebab8001fae25cbce8839aa` |
| `TO_00-25-172CL-3` | 68 | `13d03fd55e9dffa11361933e86d313d19acd45a7096337a81c85bdec3ee5e1b3` |
| `TO_00-25-172CL-4` | 92 | `ef467680f6395a4c44e0fd660ab0d014b8ce73ea62a9b0c61b8f61ea8997aa83` |
| `TO_00-25-172CL-5` | 82 | `9e43a548758c39d4690b1dd292c61e285d4eab626e714a716ec408f220ed842e` |
| `AFD-091005-056` | 18 | `496308680f89cd50afceb89279535ac70e4eca388c4377190aa625f930e8a3e2` |
| `AFD-091005-062` | 2 | `808268dba577ddaf314615931074721324072bf10065ed43017246437263e3fb` |
| `TO_00-25-203` | 76 | `de4697494d6af4f64511e6d661aec9b34921b0a6da4684ce2bc5bc0012a9a8ca` |
| `TO_34-1-3` | 12 | `0c68d09faf72d7f5a88c8548247c62a8b6e44983c862d5613f1f26b3cdd5c73b` |
| **Total** | **492** | |

Measured on the pinned files (2026-11-30, pypdf text layer, whitespace-normalised):
- **108 English queries** have all their relevant pages inside these 9 documents (mean 5.9 relevant pages per query, qrels scores 1 and 2 both count as relevant). → `default_sample = 108` (the whole eligible set; `stratify=False`).
- **123 of 492 pages** (25%) have fewer than 200 characters in the text layer.
- **19 of the 267** distinct relevant pages have fewer than 200 characters; 15 queries have at least one such page; 1 query has only such pages. (OCR is expected to move gold-page coverage clearly and recall modestly; the narrative reports whatever is measured.)

**Scanned-page extension (decisions, wave 2).** The base set has only 19 low-text relevant pages, so OCR's effect on recall would be hard to see. A pure, deterministic rule adds documents:
1. Rank the other 18 documents by the number of low-text (< 200 text-layer characters) pages that are relevant to an English query whose relevant pages all lie inside the base set plus that document. Break ties by fewer pages, then by `doc_id`.
2. Add documents in that order while the total stays ≤ 900 pages and at least 1 low-text relevant page is gained.
3. The rule runs once at `lab datasets lock` time. The resulting `doc_id` list, page total, eligible query count and low-text counts are written into §2.1 and pinned as a constant in `dataset.py`. A test re-derives the list from the pinned parquet files and asserts that it equals the constant.

CPU time grows (≈ 1–4 s per OCR'd page). Embedding cost stays ≈ $0.05 at 900 pages. If the measured gain is still small, the prose says so (decisions). `default_sample` is the whole eligible set after the extension (108 on the base set), with `stratify=False`.

`DatasetInfo(name="ViDoRe V3: Industrial reports", url=…, license="CC-BY-4.0", revision="e26c8647…", subset="<n> of 27 technical orders (<pages> pages); <q> English queries whose relevant pages are all in those documents", redistributable=True)`, with the numbers filled from the lock-time rule.

Loader (`dataset.py`): pure parsing of queries/qrels/corpus-columns into `ManualQuery(id=str(query_id), stratum="", query, query_types, gold_pages: frozenset[PageRef])`, `PageRef(doc_id, page)` (0-based). Eligibility filter is a pure function of the subset list. The corpus shards are read with column projection (`corpus_id, doc_id, page_number_in_doc`) only to map `corpus_id → PageRef`; the mapping is cached as an artifact. The shards are downloaded once (2.05 GB, verified by sha256 and cached by `HuggingFaceFiles`). That costs disk, not money, and avoids an order assumption that would have to be re-verified for each revision.

## 3. Variants (one per measured step)

Retrieval is identical for every variant: embed the query (`embedder` role → `embed` alias, `qwen3-embedding-8b`), exact cosine search in the variant's own pgvector collection, top 10 chunks (MRR@10), top 5 for recall and context tokens. **No generator, no judge.** What differs is ingestion.
- Conversions (pypdf, OCR, layout) are produced once by `lab convert chunking-ocr-ingestion` while the `ocr` profile is up, and cached by `CachedConverter` (EXT-14).
- One lesson-level `prepare` then builds all six indexes from the cached conversions, without Docling running.
- Each variant's output carries its ingestion facts (`IngestFacts`, below), so they reach `build_lesson` through the records.

| Variant id | Step(s) | Text extraction | Chunking |
|---|---|---|---|
| `text_layer_fixed` | `text-layer`, `blind-spots` | pypdf text layer, per page | fixed windows of 400 tokens, no overlap, over each document's concatenated pages (windows may span pages) |
| `ocr_fallback_fixed` | `ocr-fallback` | text layer; pages with < 200 characters re-extracted with OCR (docling-serve, `ConvertOptions(ocr="force", layout=False, page_range=(p, p))`, one conversion per page) | same fixed 400 |
| `ocr_all_fixed` | `ocr-everything` | every page OCR'd as if scanned (`ConvertOptions(ocr="force", layout=False)`), text layer ignored | same fixed 400 |
| `recursive_overlap` | `recursive` | same text as `ocr_fallback_fixed` | recursive split on `\n\n` → `\n` → sentence → word, target 400 tokens, 60-token overlap |
| `layout_sections` | `layout-aware`, `recap` | docling-serve full conversion (`ConvertOptions(ocr="auto", layout=True)`): layout model (headings, list items, tables, page headers/footers), text from the PDF cells, OCR only on bitmap regions | section chunks: new chunk at each section header; drop page headers/footers; tables serialised as Markdown and kept whole up to 800 tokens (else split by rows, header repeated); chunk text prefixed with its heading path; max 400 tokens |
| `layout_large` | `chunk-size` | same as `layout_sections` | same rules, max 1,200 tokens |

Token counts for chunking and the context-tokens metric use `tiktoken` `o200k_base` (one fixed tokenizer for all variants; stated in the metric description). Chunk → page mapping: every chunk carries the set of `PageRef`s its characters came from (character offsets for fixed/recursive; Docling item provenance for layout).

Variant params (config hash): extractor, `ocr_threshold_chars=200`, OCR preset, chunker name + `max_tokens` + `overlap`, table limit, heading-prefix flag, `k=10`, docling-serve image tag.

## 4. Metrics (`MetricDef`, chip order)

| id | label | format / precision / unit | better | description (final) | per-sample / per-variant computation |
|---|---|---|---|---|---|
| `recall_at_5` | `Recall@5` | percent / 0 / null | up | "Share of a query's relevant pages (human-verified, capped at 5) that appear among the pages of the top 5 retrieved chunks. Mean over queries." | `|pages(top5) ∩ gold| / min(|gold|, 5)` |
| `mrr` | `MRR@10` | decimal / 2 / null | up | "Mean reciprocal rank of the first chunk that comes from a relevant page (0 when none in the top 10)." | `1/rank` |
| `gold_pages_indexed` | `Relevant pages indexed` | percent / 0 / null | up | "Share of each query's relevant pages that contribute at least 50 characters of text to the index. Text that is never extracted cannot be retrieved." | per query: covered gold pages / gold pages; mean |
| `context_tokens` | `Context tokens` | integer / 0 / `tokens` | down | "Mean tokens across the top 5 chunks (o200k tokenizer): what a generator would read for each query." | sum of chunk token counts in top 5; mean |
| `ingest_ms_per_page` | `Ingest time / page` | duration_ms / 0 / null | down | "Wall time to extract text (text layer, OCR or layout analysis) and chunk it, divided by pages. CPU only, one worker; embedding excluded." | from the variant's `IngestFacts` in each record's output: (sum of `Conversion.elapsed_ms` for the conversions the variant used + chunking ms measured with `pctx.clock`) / pages. Copied into every sample's scores, so the mean is that value |

All five are measured for every step (no nulls), so every adjacent step shows deltas.

**Ingest facts used in prose** (`IngestFacts` in each variant's output, computed once in `prepare` and read from records in `build_lesson`; interpolated, never typed): `pages_total`, `pages_low_text` (< 200 chars), `pages_ocr`, `chunks`, `mean_chunk_tokens`, `cer_ocr_vs_text_layer` (for `ocr_all_fixed`: character error rate of OCR text against the text layer on pages with ≥ 200 text-layer characters, `rapidfuzz` Levenshtein on whitespace-normalised text), `header_chunk_share` (share of fixed-window chunks containing a running page header, measured by a pure detector of lines repeated on ≥ 30% of a document's pages).

## 5. Claims (lab E6)

| id | Statement | `holds(results)` |
|---|---|---|
| C1 | "The text layer leaves relevant pages unindexed" (steps 1–2) | `text_layer_fixed.gold_pages_indexed < 1.0` and `facts(text_layer_fixed).pages_low_text > 0` (from records) |
| C2 | "OCR fallback indexes more relevant pages" (step 3) | `ocr_fallback_fixed.gold_pages_indexed > text_layer_fixed.gold_pages_indexed` |
| C3 | "OCR fallback costs ingestion time" (step 3) | `ocr_fallback_fixed.ingest_ms_per_page > text_layer_fixed.ingest_ms_per_page` |
| C4 | "OCR on every page is several times slower than fallback" (step 4) | `ocr_all_fixed.ingest_ms_per_page ≥ 3 × ocr_fallback_fixed.ingest_ms_per_page` |
| C5 | "Layout-aware chunks retrieve better than fixed windows" (step 6) | `layout_sections.recall_at_5 > ocr_fallback_fixed.recall_at_5` |
| C6 | "Larger sections cost more context per query" (step 7) | `layout_large.context_tokens > layout_sections.context_tokens` |

Recall changes for OCR-everything (step 4), recursive (step 5) and large sections (step 7) are reported as measured, without a direction claim.

## 6. Cost estimate

No chat or judge calls. Embeddings only, `qwen3-embedding-8b` at **$0.01 / 1M tokens** (OpenCode Go list price, `GET https://opencode.ai/inference/go/v1/models` on 2026-11-30).

| Item | Tokens | USD |
|---|---|---|
| Index 6 collections (≤ 900 pages after the extension × ≈ 480 tokens of text, + overlap/heading prefixes, ≤ 550 k per variant) | ≤ 3.3 M | ≤ $0.033 |
| Query embeddings: ≤ 200 × 6 × ≈ 30 | ≤ 36 k | $0.0004 |
| OCR + layout (docling-serve, CPU) | — | $0 |
| **Total** | | **≤ $0.04** (≤ $0.06 with the 1.5 safety factor) |

Index embedding happens in `prepare`, so `prepare_estimate` (EXT-9) shows it in `lab estimate`. The run-time estimate alone covers only the query embeddings.

CPU time (one-time, cached by `lab convert`): OCR on the low-text pages, OCR on every page, and layout on every page. Expect 1–4 s per page for OCR and 0.5–2 s per page for layout on 4 threads. That is roughly 30–50 minutes on the 492-page base set and up to ≈ 90 minutes at 900 pages, once. CPU model and threads are recorded in `provenance.notes`. Timings come from the `lab convert` session, during which `make ocr-up` has stopped Langfuse and TEI (INF-3), so all OCR timings share one machine state.

## 7. Resources

- **OCR + layout engine: docling-serve, CPU image, in a container** (infra INF-3, compose profile `ocr`, approved in decisions). Reasons: Docling over Tesseract/docTR/RapidOCR-in-process because (a) it provides both OCR and a layout model (section headers, tables, list items, page headers/footers with page provenance), which the layout-aware step needs; (b) the lab venv stays free of torch/ONNX (lab plan constraint); (c) one HTTP API with `force_ocr`, `do_ocr`, `page_range`, `do_pdf_heading_hierarchy`, `table_mode` covers all variants. OCR engine: **RapidOCR** (decisions). Pre-flight P4 in `.planning/infra-extensions/todo.md` confirms the engine id and the layout model id from the running server. The converter's `engine` string records both, and provenance shows them (EXT-14).
  - Image: `ghcr.io/docling-project/docling-serve-cpu:v1.40.0` (released 2026-11-26; multi-arch amd64/arm64; ≈ 4.4 GB; MIT). Pin by digest at implementation.
  - Requests (made by `DoclingServeConverter`, EXT-14): `POST /v1/convert/file` with `from_formats=["pdf"]`, `to_formats=["json"]`, `force_ocr`/`do_ocr` from `ConvertOptions.ocr`, `page_range` from `ConvertOptions.page_range` (1-based; dataset pages are 0-based, so page `p` maps to `(p+1, p+1)`), `table_mode="fast"`, `do_pdf_heading_hierarchy=true`, `image_export_mode="placeholder"`.
- **pgvector:** one collection per variant: `lab_chunking_ocr_ingestion_<variant_id>` (`id text` = `<doc_id>:<chunk_no>`, `text`, `pages int[]`/`jsonb`, `tokens int`, `embedding vector(1024)`), created by `pctx.vector_store(name, 1024, exact=True)` (EXT-13). ≤ 4,000 rows each.
- **No BM25, no reranker, no LLM.** TEI not needed for this lesson.
- **Lab dependencies** (EXT-21 extra `docs`): `pypdf` (pure Python), `rapidfuzz` (CER diagnostic), `tiktoken` (already present). No torch/ONNX.
- **Artifacts:** conversions under `artifacts/conversions/` (EXT-14); chunks (JSONL with page refs and token counts) and `IngestFacts` per variant under the lesson's `prepare_version`; corpus-id mapping.

## 8. Layered Architecture Plan (Inside-Out)

`P/` = `lab/src/lab/lessons/chunking_ocr_ingestion/`, `R/` = `lab/src/lab/retrieval/` (shared, EXT-18).

- **Layer 1: Derivers (pure)**
  - `R/chunking.py`: `fixed_windows(doc_pages, max_tokens, overlap, count) -> list[Chunk]`; `recursive_split(doc_pages, max_tokens, overlap, separators, count) -> list[Chunk]`; `section_chunks(items, max_tokens, table_max, heading_prefix, count) -> list[Chunk]`. `Chunk(id, text, pages: frozenset[PageRef], tokens)`. `count` is an injected token counter (tiktoken in prod, `len(split())` in tests).
  - `P/docling_model.py`: minimal frozen Pydantic view of the DoclingDocument JSON (items with `label`, `text`, `level`, `prov[].page_no`, tables as cell grid) + `to_items(doc) -> list[LayoutItem]` (reading order, drop `page_header`/`page_footer`).
  - `P/pages.py`: `needs_ocr(text, min_chars=200) -> bool`; `normalise(text)`; `running_headers(doc_pages, min_share=0.3) -> set[str]`; `cer(ocr, reference) -> float`.
  - `P/dataset.py` (parsing): `eligible_queries(queries, qrels, mapping, docs) -> list[ManualQuery]`.
  - `P/scoring.py`: `score(sample, output) -> {recall_at_5, mrr, gold_pages_indexed, context_tokens, ingest_ms_per_page}` (gold coverage computed from the chunk index summary passed in resources, stored in output; `ingest_ms_per_page` and the numeric `IngestFacts` fields (`pages_total`, `pages_low_text`, `pages_ocr`, `chunks`, `mean_chunk_tokens`, `cer_ocr_vs_text_layer`, `header_chunk_share`, `docs`) copied from `output.facts`, constant per variant, so prose reads them with `fmt_diag` (EXT-19)).
  - `P/metrics.py`: `METRICS`, all `mean_score` over scores (no prepare channel).
  - `P/scenes.py`, `P/narrative.py` (`build_lesson`, `CLAIMS`).
- **Layer 2: Orchestration**
  - `P/documents.py`: `documents(fetcher) -> list[DocumentRef]` (EXT-14): every subset PDF with three option sets (text layer through `PypdfTextExtractor`, OCR-all, layout), plus one single-page OCR ref per low-text page, found by running pypdf in-process. Independent of the selection.
  - `P/ingest.py`: `prepare(pctx, samples) -> IngestResources`. For each of the six variant configs it reads the cached conversions (`pctx.converter`), chunks them (timed with `pctx.clock`, EXT-8), embeds in batches of 64 and upserts into its collection, then computes that variant's `IngestFacts`. Everything is derived from the subset, never from `samples`.
  - `P/variants.py`: 6 variants; `run(sample, ctx, resources)` = embed query → search top 10 in the variant's collection → `IngestOutput(chunk_ids, pages_top5, tokens_top5, rank_first_gold, facts: IngestFacts, engines: list[str])`.
  - `P/__init__.py`: `LESSON = LessonModule(id="chunking-ocr-ingestion", roles={"embedder"}, dataset=SOURCE, default_sample=108, sample_seed=20261130, stratify=False, …)`.
- **Layer 3: Adapters**
  - Framework-owned (EXT-14): the `DocumentConverter` port, `DoclingServeConverter` (`DOCLING_URL`), `PypdfTextExtractor`, `FakeConverter`, `CachedConverter`. Existing: `PgVectorStore`, `GatewayEmbedder`, `HuggingFaceFiles`.
- **Layer 4:** registry entry. Live procedure: `make ocr-up` → `lab convert chunking-ocr-ingestion` → `make ocr-down` → `lab run chunking-ocr-ingestion`.

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/chunking_ocr_ingestion/{__init__,dataset,documents,docling_model,pages,ingest,variants,scoring,metrics,scenes,narrative}.py`; (`lab/src/lab/retrieval/chunking.py` comes from EXT-18; converter adapters from EXT-14); tests under `lab/tests/lessons/chunking_ocr_ingestion/` (`test_chunking.py`, `test_section_chunks.py`, `test_pages.py`, `test_scoring.py`, `test_build_lesson.py`, `test_replay.py`); fixtures `lab/tests/fixtures/datasets/chunking-ocr-ingestion/{AFD-091005-062.pdf, queries.parquet, qrels.parquet, docling/AFD-091005-062.json, ATTRIBUTION.md}`.
- **Modify:** `lab/src/lab/lessons/__init__.py`; `lab/datasets.lock.toml`; `lessons/chunking-ocr-ingestion.json` via export only. (`pypdf` and `rapidfuzz` come with EXT-21 `docs`; `DOCLING_URL` with INF-3.)
- **Infra:** INF-3 (owned by `.planning/infra-extensions/`).

## 10. Testing & Verification Strategy

- **Unit (Layer 1):** `test_fixed_windows_cover_every_token_exactly_once_without_overlap`; `test_a_window_spanning_two_pages_maps_to_both_pages`; `test_recursive_split_prefers_paragraph_breaks_over_mid_sentence_cuts`; `test_overlap_repeats_the_tail_of_the_previous_chunk`; `test_section_chunks_start_at_headings_and_carry_the_heading_path`; `test_tables_stay_whole_until_the_limit_then_split_by_rows_with_header`; `test_running_headers_are_detected_when_repeated_on_a_third_of_pages`; `test_page_needs_ocr_below_200_characters`; `test_cer_is_zero_for_identical_text`; `test_recall_counts_a_relevant_page_once_even_if_several_chunks_hit_it`; `test_eligible_queries_require_all_relevant_pages_in_the_subset` (real qrels rows).
- **Adapter (framework, EXT-14 tests):** `DoclingServeConverter` against recorded docling-serve responses. **Lesson:** the Docling JSON fixture for `AFD-091005-062` is parsed into `LayoutItem`s; `test_documents_do_not_depend_on_the_selection`; `test_subset_extension_rule_reproduces_the_pinned_document_list`.
- **Lesson:** `build_lesson` on recorded results (records carry `IngestFacts`) validates; claims hold on the fixture; offline replay with cassettes for query embeddings.
- **Manual:** compare `page_number_in_doc` (0-based) with pypdf page indices on 3 documents (text similarity between dataset `markdown` and pypdf text of the same page) before the full run.

## 11. Change Requests

**Lab framework** (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-24 (OpenCode Go session header and quota stop; every live lesson);
  - EXT-1 (reasoning probe; no chat here, but `lab doctor` runs it);
  - EXT-8 (`pctx.clock`, `pctx.files`);
  - EXT-13 (exact search, was CR-L7);
  - EXT-14 (converter port, conversion cache, `lab convert`, converter engines in provenance, `page_range`; was CR-L6, CR-L10, CR-L12).
- **Non-blocking:** EXT-9 (prepare estimate), EXT-18 (`chunking.py`, was CR-L5), EXT-19 (`fmt_diag`), EXT-21 `docs`.
- **Rejected:** CR-L1 variant-scoped prepare and `PrepareReport`. Ingest facts travel in variant outputs (lab-extensions §2.1).

**Contract:** CR-C1 (documentation only): `ModelRef.name` for components not served by the LiteLLM gateway (OCR engine, layout model) is the pinned engine/model identifier with version. No schema change.

**Infra:** INF-3 in `.planning/infra-extensions/spec.md`.
- Service `docling` (`docling-serve-cpu:v1.40.0`, pinned by digest), profile `ocr`, port 5001, 4 GB limit, `DOCLING_URL`.
- `make ocr-up` stops the Langfuse stack and `tei-rerank` first, and `make ocr-down` restores them (decisions). Docker Desktop needs ≥ 10 GiB (decisions, user action).
- Not deployed to the VPS. Also used by `capstone-document-qa`.

## 12. Resolved questions (wave 2 review)

- **Q1 docling-serve:** approved by decisions (profile `ocr`, RapidOCR).
- **Q2 page mapping:** download the shards once and project 3 columns (§2).
- **Q3 engine ids:** confirmed from the running server in infra pre-flight P4 and recorded in the converter's `engine` string.
- **Q4 Docker memory:** decisions. Docker Desktop ≥ 10 GiB; `ocr-up` stops Langfuse and TEI; only `lab convert` runs while it is up.
- **Q5 small OCR effect:** decisions. Extend the subset with scanned pages (§2.1 rule); if the gain is still small, the prose says so.

## 13. Decisions Taken

1. ViDoRe v3 Industrial (US Air Force technical orders), not DocVQA (unclear licence) and not the benchmark's provided per-page `markdown` (it would bypass the ingestion being taught).
2. Page-level relevance as the common currency across chunking strategies.
3. Retriever held fixed (qwen3-embedding-8b, exact cosine, top-k); no LLM in this lesson.
4. OCR via docling-serve CPU container, opt-in profile; RapidOCR; conversions cached and produced by `lab convert` outside `lab run`.
5. Simulated "scanned archive" (force OCR on every page) as the tradeoff step: measures OCR's time cost and its text error rate against the born-digital text layer on the same pages.
6. Whole eligible query set instead of a sample.
