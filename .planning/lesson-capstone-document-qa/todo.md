# Todo: Lesson `capstone-document-qa`

## Preparation
- [x] Wave 2 review: spec §12 resolved, `state: confirmed`.
- [x] Blocking lab extensions merged (`.planning/lab-extensions/`): EXT-1, EXT-5, EXT-8, EXT-12, EXT-13, EXT-14, EXT-21 (`docs`, `eval`), EXT-24. Nice to have: EXT-9, EXT-11, EXT-18, EXT-19. EXT-22 only if the pinned Ragas metric needs embeddings. No contract change.
- [ ] Infra INF-2 (`--auto-truncate`) and INF-3 (Docling profile `ocr`, pre-flight P4) available; Docker Desktop ≥ 10 GiB (user action).
- [x] Pin Ragas; confirm whether `AnswerCorrectness` is legacy (then `FactualCorrectness`) and whether it needs embeddings. → `FactualCorrectness(mode=f1)` via ragas 0.4.4; no embeddings needed.
- [ ] `lab datasets fetch|lock capstone-document-qa`: Qasper parquet (test + validation) at `06806e46…`; arXiv v1 PDFs for all 62 candidate papers and the calibration papers, with sha256 (EXT-5 polite fetch, 3 s apart).
- [ ] V-step: convert 3 papers with Docling (OCR off); measure evidence-mapping coverage by hand-checking 10 evidence items; confirm chunk sizes fit 512 reranker tokens.

## Implementation Steps (Inside-Out)
- [x] 1. Layer 1 + unit tests: `dataset.py` (labels, reference answers), `evidence.py`, `thresholds.py`, `guardrails.py` (gate, validator, `is_refusal`), `prompts.py` (`CITED_ANSWER_FORMAT`), `scoring.py` (metrics + diagnostics + `failure_class`), `metrics.py`.
- [x] 2. Use shared `lab/src/lab/retrieval/` chunking, fusion and tokenize (EXT-18) and exact filtered search (EXT-13).
- [x] 3. Fixtures: Qasper rows for 1–2 papers, `full_text` JSON, a recorded Docling JSON for a CC-BY paper (id in `ATTRIBUTION.md`).
- [x] 4. Layer 2: `documents.py`, `prepare.py` (full candidate list via `pctx.files`, conversions from the cache, both chunk families, embed, BM25 per paper, evidence maps, calibration with `pctx.reranker`, thresholds), `pipeline.py` (`ctx.stage`), `variants.py` (5, outputs carry `IngestFacts`), `judge.py` (`ctx.unmeasured`), `__init__.py`, registry.
- [x] 5. `scenes.py` (8 builders), `narrative.py` (`build_lesson`, claims C1–C6, example selectors, `fmt_metric` / `fmt_diag`); `build_lesson` test on recorded results.

## Live Run (outside Go's 2× windows)
- [ ] `make ocr-up` → `lab convert capstone-document-qa` → `make ocr-down`.
- [ ] `lab estimate`; probe `lab run capstone-document-qa --sample 6` (runs `prepare`: check coverage ≥ 85% and thresholds); `lab report`; choose n (80, or 60 if the probe costs more).
- [ ] Full run `lab run capstone-document-qa --max-usd 0.50`; `lab report` (`overlapping_steps`); revise prose for failed or noisy claims; `lab export`; `make contract-check`; site preview.
- [ ] `lab publish capstone-document-qa` (human decision).

## Verification & Polish
- [x] Unit + build_lesson + FakeConverter prepare tests green (`26 passed`).
- [ ] `make lab-check`, `make contract-check` (after live export).
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
