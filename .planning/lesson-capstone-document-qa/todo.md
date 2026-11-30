# Todo: Lesson `capstone-document-qa`

## Preparation
- [ ] Grill this plan; resolve spec §12 Q1–Q6; set `state: confirmed`.
- [ ] Lab CRs L1–L8, L11–L13 accepted in `.planning/lab/spec.md` (or workarounds chosen). No contract change.
- [ ] Infra I-2 (Docling, shared with `chunking-ocr-ingestion`) available.
- [ ] `lab datasets fetch|lock capstone-document-qa`: Qasper parquet (test + validation) at `06806e46…`; arXiv v1 PDFs for the sampled and calibration papers with sha256 (rate-limited).
- [ ] V-step: convert 3 papers with Docling (OCR off); measure evidence-mapping coverage by hand-checking 10 evidence items; confirm chunk sizes fit 512 reranker tokens.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 + unit tests: `dataset.py` (labels, reference answers), `evidence.py`, `thresholds.py`, `guardrails.py` (gate, validator, `is_refusal`), `prompts.py`, `scoring.py` (metrics + diagnostics + `failure_class`), `metrics.py`.
- [ ] 2. Shared `lab/src/lab/retrieval/` chunking/fusion/tokenize available (CR-L5); add filtered exact search (CR-L7).
- [ ] 3. Fixtures: Qasper rows for 1–2 papers, `full_text` JSON, recorded Docling JSON for a CC-BY paper (Q5), `ATTRIBUTION.md`.
- [ ] 4. Layer 2: `prepare.py` (fetch, extract, chunk both families, embed, BM25 per paper, evidence maps, calibration, thresholds, prepare report), `pipeline.py`, `variants.py` (5), `judge.py`, `__init__.py`, registry.
- [ ] 5. `scenes.py` (8 builders), `narrative.py` (`build_lesson`, claims C1–C6, example selectors); `build_lesson` test on recorded results.

## Live Run
- [ ] `make ocr-up`; `lab prepare capstone-document-qa`; check coverage ≥ 85% and thresholds; `make ocr-down`.
- [ ] `lab estimate`; probe `lab run capstone-document-qa --sample 6`; `lab report`; choose n (80 promo / 50 list).
- [ ] Full run; `lab report` (paired CIs); revise prose for failed/noisy claims; `lab export`; `make contract-check`; site preview.
- [ ] `lab publish capstone-document-qa` (human decision).

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`.
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
