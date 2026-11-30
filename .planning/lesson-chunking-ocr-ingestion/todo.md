# Todo: Lesson `chunking-ocr-ingestion`

## Preparation
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §12 resolved; `state: confirmed`.
- [ ] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1, EXT-8, EXT-13, EXT-14; also EXT-9, EXT-18, EXT-19, EXT-21 `docs`. Contract CR-C1 (doc only).
- [ ] Infra extensions merged (`.planning/infra-extensions/`): INF-3 (`docling` under profile `ocr`, `make ocr-up/ocr-down` stopping and restoring Langfuse and TEI, `DOCLING_URL`, `docling.health`).
- [ ] User action (decisions): Docker Desktop memory ≥ 10 GiB.
- [ ] Pre-flight (infra P4): start docling-serve, confirm the RapidOCR engine id, the layout model id and that `page_range` works for one page; convert `AFD-091005-062.pdf` (layout JSON + forced OCR text) and save as fixtures.
- [ ] `lab datasets fetch|lock chunking-ocr-ingestion` (revision `e26c8647…`; queries, qrels, documents_metadata, corpus shards for the page mapping, subset PDFs with sha256).
- [ ] Run the scanned-page extension rule (spec §2.1) on the pinned files; pin the resulting document list in `dataset.py`; update §2.1 counts.
- [ ] Verify 0-based `page_number_in_doc` aligns with pypdf page indices on 3 documents.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 + unit tests: `retrieval/chunking.py` (fixed, recursive, section, table split; EXT-18), `pages.py` (OCR routing, running headers, CER), `docling_model.py` (JSON → layout items), `dataset.py` (eligibility, subset extension rule), `scoring.py` (copies `IngestFacts` into scores), `metrics.py`.
- [ ] 2. Fixtures: `AFD-091005-062.pdf`, its queries/qrels rows, Docling JSON, `ATTRIBUTION.md`.
- [ ] 3. Layer 2: `documents.py` (`DocumentRef`s for `lab convert`, selection-independent), `ingest.py` (lesson-level `prepare`: cached conversions → chunk (timed with `pctx.clock`) → embed → upsert into exact collections; `IngestFacts` per variant), `variants.py` (6 variants), `__init__.py` (`LESSON` with `documents=`), registry.
- [ ] 4. `scenes.py` (8 builders) and `narrative.py` (`build_lesson`, claims C1–C6); `build_lesson` test on recorded results whose records carry `IngestFacts`.

## Live Run
- [ ] `make ocr-up`; `lab convert chunking-ocr-ingestion` (≈ 30–90 min CPU, once); `make ocr-down`.
- [ ] `lab estimate` (≤ $0.06 with the safety factor, `prepare` line included); `lab run chunking-ocr-ingestion`; `lab report` (CIs, overlapping pairs).
- [ ] Revise prose for failing or noisy claims; `lab export`; `make contract-check`; site preview.
- [ ] `lab publish chunking-ocr-ingestion` (human decision).

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`.
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
