---
state: draft
complexity: medium
ticket: N/A
branch: main
lesson_id: chunking-ocr-ingestion
---

# Specification: Lesson `chunking-ocr-ingestion` — Chunking and document ingestion with OCR

Inputs: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding: `embed = bge-m3`, 1024 dims; US$ 0.50 per lesson), `.planning/lesson-contract/spec.md` + `contract/src/lesson_contract/`, `.planning/lab/spec.md`, `.planning/infra/spec.md`.

## 1. Summary & Goals

**Problem.** A maintenance team needs to search a set of US Air Force technical orders: long PDF manuals (fuel servicing procedures, checklists, safety guidance) where a quarter of the pages carry almost no extractable text: diagrams, scanned inserts, tables saved as images. Each page also repeats running headers, and procedures are numbered step lists that a naive splitter cuts in half. The lesson measures how **ingestion choices** (text extraction, OCR policy, chunking strategy, chunk size) change **retrieval recall** and **ingestion cost**, with the retriever held fixed (bge-m3 + pgvector, top-k).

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

Nine documents, chosen because they are dense in single-document queries and small enough to OCR on CPU:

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

`DatasetInfo(name="ViDoRe V3: Industrial reports", url=…, license="CC-BY-4.0", revision="e26c8647…", subset="9 of 27 technical orders (492 pages); 108 English queries whose relevant pages are all in those documents", redistributable=True)`.

Loader (`dataset.py`): pure parsing of queries/qrels/corpus-columns into `ManualQuery(id=str(query_id), stratum="", query, query_types, gold_pages: frozenset[PageRef])`, `PageRef(doc_id, page)` (0-based). Eligibility filter is a pure function of the subset list. The corpus shards are read with column projection (`corpus_id, doc_id, page_number_in_doc`) only to map `corpus_id → PageRef`; the mapping is cached as an artifact (open question Q2 on avoiding the 2.05 GB shard download).

## 3. Variants (one per measured step)

Retrieval is identical for every variant: embed the query (`embedder` role → `embed` alias, `bge-m3`), exact cosine search in the variant's own pgvector collection, top 10 chunks (MRR@10), top 5 for recall and context tokens. **No generator, no judge.** What differs is ingestion, done once per variant in a variant-scoped prepare (CR-L1) and cached.

| Variant id | Step(s) | Text extraction | Chunking |
|---|---|---|---|
| `text_layer_fixed` | `text-layer`, `blind-spots` | pypdf text layer, per page | fixed windows of 400 tokens, no overlap, over each document's concatenated pages (windows may span pages) |
| `ocr_fallback_fixed` | `ocr-fallback` | text layer; pages with < 200 characters re-extracted with OCR (docling-serve, `force_ocr`, single page) | same fixed 400 |
| `ocr_all_fixed` | `ocr-everything` | every page OCR'd as if scanned (docling-serve `force_ocr`), text layer ignored | same fixed 400 |
| `recursive_overlap` | `recursive` | same text as `ocr_fallback_fixed` | recursive split on `\n\n` → `\n` → sentence → word, target 400 tokens, 60-token overlap |
| `layout_sections` | `layout-aware`, `recap` | docling-serve full conversion: layout model (headings, list items, tables, page headers/footers), text from the PDF cells, OCR only on bitmap regions | section chunks: new chunk at each section header; drop page headers/footers; tables serialised as Markdown and kept whole up to 800 tokens (else split by rows, header repeated); chunk text prefixed with its heading path; max 400 tokens |
| `layout_large` | `chunk-size` | same as `layout_sections` | same rules, max 1,200 tokens |

Token counts for chunking and the context-tokens metric use `tiktoken` `o200k_base` (one fixed tokenizer for all variants; stated in the metric description). Chunk → page mapping: every chunk carries the set of `PageRef`s its characters came from (character offsets for fixed/recursive; Docling item provenance for layout).

Variant params (config hash): extractor, `ocr_threshold_chars=200`, OCR preset, chunker name + `max_tokens` + `overlap`, table limit, heading-prefix flag, `k=10`, docling-serve image tag.

## 4. Metrics (`MetricDef`, chip order)

| id | label | format / precision / unit | better | description (final) | per-sample / per-variant computation |
|---|---|---|---|---|---|
| `recall_at_5` | `Recall@5` | percent / 0 / null | up | "Share of a query's relevant pages (human-verified, capped at 5) that appear among the pages of the top 5 retrieved chunks. Mean over queries." | `|pages(top5) ∩ gold| / min(|gold|, 5)` |
| `mrr_at_10` | `MRR@10` | decimal / 2 / null | up | "Mean reciprocal rank of the first chunk that comes from a relevant page (0 when none in the top 10)." | `1/rank` |
| `gold_pages_indexed` | `Relevant pages indexed` | percent / 0 / null | up | "Share of each query's relevant pages that contribute at least 50 characters of text to the index. Text that is never extracted cannot be retrieved." | per query: covered gold pages / gold pages; mean |
| `context_tokens` | `Context tokens` | integer / 0 / `tokens` | down | "Mean tokens across the top 5 chunks (o200k tokenizer): what a generator would read for each query." | sum of chunk token counts in top 5; mean |
| `ingest_ms_per_page` | `Ingest time / page` | duration_ms / 0 / null | down | "Wall time to extract text (text layer, OCR or layout analysis) and chunk it, divided by pages. CPU only, one worker; embedding excluded." | from the variant's `PrepareReport` (CR-L1): total extract+chunk ms / 492 |

All five are measured for every step (no nulls), so every adjacent step shows deltas.

**Prepare-report facts used in prose** (CR-L1, interpolated, never typed): `pages_total` (492), `pages_low_text` (< 200 chars), `pages_ocr`, `chunks`, `mean_chunk_tokens`, `cer_ocr_vs_text_layer` (for `ocr_all_fixed`: character error rate of OCR text against the text layer on pages with ≥ 200 text-layer characters, `rapidfuzz` Levenshtein on whitespace-normalised text), `header_chunk_share` (share of fixed-window chunks containing a running page header, measured by a pure detector of lines repeated on ≥ 30% of a document's pages).

## 5. Claims (lab E6)

| id | Statement | `holds(results)` |
|---|---|---|
| C1 | "The text layer leaves relevant pages unindexed" (steps 1–2) | `text_layer_fixed.gold_pages_indexed < 1.0` and `prep(text_layer_fixed).pages_low_text > 0` |
| C2 | "OCR fallback indexes more relevant pages" (step 3) | `ocr_fallback_fixed.gold_pages_indexed > text_layer_fixed.gold_pages_indexed` |
| C3 | "OCR fallback costs ingestion time" (step 3) | `ocr_fallback_fixed.ingest_ms_per_page > text_layer_fixed.ingest_ms_per_page` |
| C4 | "OCR on every page is several times slower than fallback" (step 4) | `ocr_all_fixed.ingest_ms_per_page ≥ 3 × ocr_fallback_fixed.ingest_ms_per_page` |
| C5 | "Layout-aware chunks retrieve better than fixed windows" (step 6) | `layout_sections.recall_at_5 > ocr_fallback_fixed.recall_at_5` |
| C6 | "Larger sections cost more context per query" (step 7) | `layout_large.context_tokens > layout_sections.context_tokens` |

Recall changes for OCR-everything (step 4), recursive (step 5) and large sections (step 7) are reported as measured, without a direction claim.

## 6. Cost estimate

No chat or judge calls. Embeddings only, `bge-m3` at **$0.01 / 1M tokens** (OpenCode, verified 2026-11-30 at https://opencode.ai/docs/zen/).

| Item | Tokens | USD |
|---|---|---|
| Index 6 collections (≈ 492 pages × ≈ 480 tokens of text, + overlap/heading prefixes, ≈ 250–300 k per variant) | ≈ 1.6 M | $0.016 |
| Query embeddings: 108 × 6 × ≈ 30 | ≈ 20 k | $0.0002 |
| OCR + layout (docling-serve, CPU) | — | $0 |
| **Total** | | **≈ $0.02** (≈ $0.03 with the 1.5 safety factor) |

CPU time (one-time, cached): OCR fallback ≈ 123 pages, OCR-all 492 pages, layout 492 pages. Expect 1–4 s per page for OCR and 0.5–2 s per page for layout on 4 threads → roughly 30–50 minutes total, once. Recorded in the prepare report and in `provenance.notes` (CPU model, threads).

## 7. Resources

- **OCR + layout engine: docling-serve, CPU image, in a container** (infra addition I-2). Decision: Docling over Tesseract/docTR/RapidOCR-in-process because (a) it provides both OCR and a layout model (section headers, tables, list items, page headers/footers with page provenance), which the layout-aware step needs; (b) the lab venv stays free of torch/ONNX (lab plan constraint); (c) one HTTP API with `force_ocr`, `do_ocr`, `page_range`, `do_pdf_heading_hierarchy`, `table_mode` covers all variants. OCR preset: **RapidOCR** (ONNX, fastest CPU option among Docling's engines); fallback preset Tesseract if RapidOCR is unavailable in the image (verify the preset ids with the server's presets endpoint in V-step; open question Q3).
  - Image: `ghcr.io/docling-project/docling-serve-cpu:v1.40.0` (released 2026-11-26; multi-arch amd64/arm64; ≈ 4.4 GB; MIT). Pin by digest at implementation.
  - Requests: `POST /v1/convert/file` (or `/v1/convert/source`) with `from_formats=["pdf"]`, `to_formats=["json"]` (layout) or `["text"]` (OCR), `force_ocr`, `page_range=[p+1, p+1]` (1-based) for per-page OCR, `table_mode="fast"`, `do_pdf_heading_hierarchy=true`, `image_export_mode="placeholder"`.
- **pgvector:** one collection per variant: `lab_chunking_ocr_ingestion_<variant_id>` (`id text` = `<doc_id>:<chunk_no>`, `text`, `pages int[]`/`jsonb`, `tokens int`, `embedding vector(1024)`), exact search (CR-L7). ≤ 2,000 rows each.
- **No BM25, no reranker, no LLM.** TEI not needed for this lesson.
- **Lab dependencies** (extra `ingest`): `pypdf` (pure Python), `rapidfuzz` (CER diagnostic), `tiktoken` (already present). No torch/ONNX.
- **Artifacts:** per-variant pages text (JSONL), chunks (JSONL with page refs and token counts), Docling JSON per document, prepare report (timings, counts, CER), corpus-id mapping.

## 8. Layered Architecture Plan (Inside-Out)

`P/` = `lab/src/lab/lessons/chunking_ocr_ingestion/`, `R/` = `lab/src/lab/retrieval/` (shared, CR-L5).

- **Layer 1: Derivers (pure)**
  - `R/chunking.py`: `fixed_windows(doc_pages, max_tokens, overlap, count) -> list[Chunk]`; `recursive_split(doc_pages, max_tokens, overlap, separators, count) -> list[Chunk]`; `section_chunks(items, max_tokens, table_max, heading_prefix, count) -> list[Chunk]`. `Chunk(id, text, pages: frozenset[PageRef], tokens)`. `count` is an injected token counter (tiktoken in prod, `len(split())` in tests).
  - `P/docling_model.py`: minimal frozen Pydantic view of the DoclingDocument JSON (items with `label`, `text`, `level`, `prov[].page_no`, tables as cell grid) + `to_items(doc) -> list[LayoutItem]` (reading order, drop `page_header`/`page_footer`).
  - `P/pages.py`: `needs_ocr(text, min_chars=200) -> bool`; `normalise(text)`; `running_headers(doc_pages, min_share=0.3) -> set[str]`; `cer(ocr, reference) -> float`.
  - `P/dataset.py` (parsing): `eligible_queries(queries, qrels, mapping, docs) -> list[ManualQuery]`.
  - `P/scoring.py`: `score(sample, output) -> {recall_at_5, mrr_at_10, gold_pages_indexed, context_tokens}` (gold coverage computed from the chunk index summary passed in resources, stored in output).
  - `P/metrics.py`: `METRICS` incl. `prepare_metric("ingest_ms_per_page")` (CR-L1).
  - `P/scenes.py`, `P/narrative.py` (`build_lesson`, `CLAIMS`).
- **Layer 2: Orchestration**
  - `P/ingest.py`: `prepare_variant(pctx, variant) -> (IndexHandle, PrepareReport)`: extract (pypdf / OCR fallback / OCR all / Docling layout) → chunk → embed (batches of 64) → upsert; times extract+chunk with the framework clock; cached by `(variant params, dataset revision, docling image tag)`.
  - `P/variants.py`: 6 variants; `run(sample, ctx, resources)` = embed query → search top 10 in the variant's collection → `IngestOutput(chunk_ids, pages_top5, tokens_top5, rank_first_gold)`.
  - `P/__init__.py`: `LESSON = LessonModule(id="chunking-ocr-ingestion", roles={"embedder"}, dataset=SOURCE, default_sample=108, sample_seed=20261130, stratify=False, …)`.
- **Layer 3: Adapters**
  - New port `DocumentConverter` + `DoclingServeConverter` (httpx; `DOCLING_URL`) + `FakeConverter` (CR-L6). `PdfTextExtractor` (pypdf) adapter. Existing: `PgVectorStore`, `GatewayEmbedder`, `HuggingFaceFiles`.
- **Layer 4:** registry entry; `lab prepare chunking-ocr-ingestion` (CR-L10) to run ingestion while the OCR container is up.

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/chunking_ocr_ingestion/{__init__,dataset,docling_model,pages,ingest,variants,scoring,metrics,scenes,narrative}.py`; `lab/src/lab/retrieval/chunking.py` (CR-L5); `lab/src/lab/adapters/docling.py`, `lab/src/lab/adapters/pdf_text.py` (CR-L6); tests under `lab/tests/lessons/chunking_ocr_ingestion/` (`test_chunking.py`, `test_section_chunks.py`, `test_pages.py`, `test_scoring.py`, `test_build_lesson.py`, `test_replay.py`); fixtures `lab/tests/fixtures/datasets/chunking-ocr-ingestion/{AFD-091005-062.pdf, queries.parquet, qrels.parquet, docling/AFD-091005-062.json, ATTRIBUTION.md}`.
- **Modify:** `lab/src/lab/lessons/__init__.py`; `lab/pyproject.toml` (extra `ingest` = `pypdf`, `rapidfuzz`); `lab/datasets.lock.toml`; `.env.example` (`DOCLING_URL`, owned by infra); `lessons/chunking-ocr-ingestion.json` via export only.
- **Infra (request, I-2):** see §11.

## 10. Testing & Verification Strategy

- **Unit (Layer 1):** `test_fixed_windows_cover_every_token_exactly_once_without_overlap`; `test_a_window_spanning_two_pages_maps_to_both_pages`; `test_recursive_split_prefers_paragraph_breaks_over_mid_sentence_cuts`; `test_overlap_repeats_the_tail_of_the_previous_chunk`; `test_section_chunks_start_at_headings_and_carry_the_heading_path`; `test_tables_stay_whole_until_the_limit_then_split_by_rows_with_header`; `test_running_headers_are_detected_when_repeated_on_a_third_of_pages`; `test_page_needs_ocr_below_200_characters`; `test_cer_is_zero_for_identical_text`; `test_recall_counts_a_relevant_page_once_even_if_several_chunks_hit_it`; `test_eligible_queries_require_all_relevant_pages_in_the_subset` (real qrels rows).
- **Adapter:** `DoclingServeConverter` against recorded docling-serve JSON responses (`respx`), including timeout and 5xx handling; Docling JSON fixture for `AFD-091005-062` parsed into `LayoutItem`s.
- **Lesson:** `build_lesson` on recorded results + recorded prepare reports validates; claims hold on the fixture; offline replay with cassettes for query embeddings.
- **Manual:** compare `page_number_in_doc` (0-based) with pypdf page indices on 3 documents (text similarity between dataset `markdown` and pypdf text of the same page) before the full run.

## 11. Change Requests

**Lab framework** (shared numbering across lesson plans):
- **CR-L1 Variant-scoped prepare with a measured report:** `Variant.prepare(pctx, samples) -> (R, PrepareReport)` (or `LessonModule.prepare_variant`), cached per variant config; `PrepareReport{metrics: dict[str, float], facts: dict[str, JSON], wall_ms, calls}` stored in the run cache, exposed to aggregators (`AggregationContext.prepare_report`) and to `build_lesson` (`VariantResult.prepare`). Prepare spend counts in the budget, not in step cost. Needed for `ingest_ms_per_page` and prose facts. Workaround: lesson-level `prepare` builds all indexes and writes a JSON report that a lesson-local aggregator reads from the artifact cache (couples aggregators to the cache layout).
- **CR-L5 Shared retrieval derivers** (`lab/src/lab/retrieval/chunking.py`).
- **CR-L6 `DocumentConverter` port** + `DoclingServeConverter`, `FakeConverter`, `PdfTextExtractor`; `lab doctor` check `docling.health` (`skipped` when `DOCLING_URL` unset).
- **CR-L7 Exact vector search** (`index="exact"`).
- **CR-L10 `lab prepare <lesson>`** subcommand: run ingestion only (so the OCR container can be started, used and stopped before `lab run`).
- **CR-L12 Non-gateway models in provenance:** `LessonModule.static_models` (e.g. `ModelRef(role="ocr", name="docling-serve 1.40.0 / RapidOCR")`, `ModelRef(role="layout", name="docling-serve 1.40.0 / <layout model id>")`), version read from the server at prepare time and recorded in the manifest.

**Contract:** CR-C1 (documentation only): `ModelRef.name` for components not served by the LiteLLM gateway (OCR engine, layout model) is the pinned engine/model identifier with version. No schema change.

**Infra I-2 (new service, opt-in profile):**
```yaml
docling:
  image: ghcr.io/docling-project/docling-serve-cpu:v1.40.0   # pin digest
  profiles: ["ocr"]
  ports: ["127.0.0.1:5001:5001"]
  environment:
    DOCLING_NUM_THREADS: "4"
    UVICORN_WORKERS: "1"
    DOCLING_SERVE_MAX_SYNC_WAIT: "600"
    DOCLING_SERVE_ENABLE_UI: "false"
  deploy: { resources: { limits: { memory: 4g } } }
  healthcheck: { test: ["CMD", "curl", "-fsS", "http://localhost:5001/health"], interval: 15s, start_period: 120s }
```
Makefile: `ocr-up` (`$(COMPOSE) --profile ocr up -d docling`), `ocr-down`. `.env.example`: `DOCLING_URL=http://localhost:5001`. Smoke: `docling.health` only when the profile is running. Memory: +4 GB ceiling while active; with the full stack this needs Docker Desktop ≥ 14 GiB, or ingest with Langfuse stopped (ingestion makes no LLM calls). Not deployed to the VPS (lab runs on the laptop, decisions.md). Also used by `capstone-document-qa`.

## 12. Open Questions

- **Q1** docling-serve as an opt-in compose service (profile `ocr`, 4 GB): approve? Alternative: Tesseract CLI container (≈ 100 MB) with no layout model, which would turn step 6 into heuristic heading detection from font sizes.
- **Q2** The page mapping lives in the 2.05 GB corpus shards (images). Options: download once and project 3 columns (default), or verify once that `corpus_id` order equals `documents_metadata` order × page and derive the mapping from page counts (no shard download; must be re-verified per revision).
- **Q3** OCR preset id (RapidOCR vs Tesseract) and Docling's layout model id in v1.40.0, to confirm from the running server.
- **Q4** Docker Desktop memory: raise to 14 GiB, or stop Langfuse during `lab prepare`?
- **Q5** Recall effect of OCR may be small here (19 of 267 relevant pages are low-text). Accept an honest "small recall gain, large coverage gain" story, or add documents with more image-only relevant pages (raises CPU time, not cost)?

## 13. Decisions Taken

1. ViDoRe v3 Industrial (US Air Force technical orders), not DocVQA (unclear licence) and not the benchmark's provided per-page `markdown` (it would bypass the ingestion being taught).
2. Page-level relevance as the common currency across chunking strategies.
3. Retriever held fixed (bge-m3, exact cosine, top-k); no LLM in this lesson.
4. OCR via docling-serve CPU container, opt-in profile; RapidOCR preset.
5. Simulated "scanned archive" (force OCR on every page) as the tradeoff step: measures OCR's time cost and its text error rate against the born-digital text layer on the same pages.
6. Whole eligible query set (108) instead of a sample.
