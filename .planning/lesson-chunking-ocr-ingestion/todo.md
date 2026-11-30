# Todo: Lesson `chunking-ocr-ingestion`

## Preparation
- [ ] Grill this plan; resolve spec §12 Q1–Q5; set `state: confirmed`.
- [ ] Lab CRs L1, L5, L6, L7, L10, L12 accepted in `.planning/lab/spec.md` (or adopt workarounds). Contract CR-C1 (doc only).
- [ ] Infra I-2: `docling` service under compose profile `ocr` (`docling-serve-cpu:v1.40.0`, pinned digest, 4 GB limit), `make ocr-up/ocr-down`, `DOCLING_URL` in `.env.example`, `docling.health` smoke check.
- [ ] Docker Desktop memory decision (≥ 14 GiB, or stop Langfuse while ingesting).
- [ ] V-step: start docling-serve, list presets, confirm RapidOCR preset id and layout model id; convert `AFD-091005-062.pdf` (layout JSON + forced OCR text) and save as fixtures.
- [ ] `lab datasets fetch|lock chunking-ocr-ingestion` (revision `e26c8647…`; queries, qrels, documents_metadata, corpus shards or derived mapping per Q2, 9 PDFs with sha256).
- [ ] Verify 0-based `page_number_in_doc` aligns with pypdf page indices on 3 documents.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 + unit tests: `retrieval/chunking.py` (fixed, recursive, section, table split), `pages.py` (OCR routing, running headers, CER), `docling_model.py` (JSON → layout items), `dataset.py` (eligibility), `scoring.py`, `metrics.py`.
- [ ] 2. Fixtures: `AFD-091005-062.pdf`, its queries/qrels rows, Docling JSON, `ATTRIBUTION.md`.
- [ ] 3. Layer 3 (framework, CR-L6): `DoclingServeConverter`, `PdfTextExtractor`, `FakeConverter`, adapter tests with recorded responses.
- [ ] 4. Layer 2: `ingest.py` (variant-scoped prepare: extract → chunk → embed → upsert; timings; prepare report), `variants.py` (6 variants), `__init__.py` (`LESSON`), registry.
- [ ] 5. `scenes.py` (8 builders) and `narrative.py` (`build_lesson`, claims C1–C6); `build_lesson` test on recorded results + prepare reports.

## Live Run
- [ ] `make ocr-up`; `lab prepare chunking-ocr-ingestion` (≈ 30–50 min CPU, once); `make ocr-down`.
- [ ] `lab estimate` (≈ $0.02); `lab run chunking-ocr-ingestion`; `lab report` (CIs, flagged pairs).
- [ ] Revise prose for failing or noisy claims; `lab export`; `make contract-check`; site preview.
- [ ] `lab publish chunking-ocr-ingestion` (human decision).

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`.
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
