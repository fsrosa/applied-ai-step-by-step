# Todo: Lesson `rag-hybrid-rerank`

## Preparation
- [ ] Grill this plan (`/grill-me-wap`); resolve spec §12 Q1–Q5; set `state: confirmed`.
- [ ] Confirm lab CRs L2, L3, L4, L5, L7, L8, L9, L11 are accepted (or adopt the listed workarounds) in `.planning/lab/spec.md`.
- [ ] Infra I-1: `MAX_CLIENT_BATCH_SIZE=128` on `tei-rerank` (or rely on adapter batching, CR-L8).
- [ ] `lab datasets fetch rag-hybrid-rerank` + `lab datasets lock` (pin revision `8a845907…`, verify CC-BY-2.5 from card metadata, record sha256).
- [ ] Add `deepseek-v4.1-flash`, `gpt-6-luna`, `bge-m3` prices (and source URL, capture date, promo flag) to `lab/config/pricing.toml` if not already there.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 derivers + unit tests: `retrieval/fusion.py` (RRF), `retrieval/tokenize.py` (BM25 tokens), `text.py` (df table, rare terms), `dataset.py` parsing + corpus construction, `prompts.py`, `scoring.py`, `slices.py`, `metrics.py` (`only_if_generated`).
- [ ] 2. Commit the 10-question BioASQ fixture subset + `ATTRIBUTION.md`; scoring and rare-term tests run on it.
- [ ] 3. Layer 2: `prepare.py` (embed + upsert 6,081 abstracts with exact-search collection, build BM25, df table; artifact cache), `variants.py` (5 variants, `ctx.span("retrieval")`, concurrent legs), `judge.py` (Ragas faithfulness + answer correctness via judge role), `__init__.py` (`LESSON`), registry entry.
- [ ] 4. `scenes.py` (7 pure scene builders from narrative.md, measured badges/payloads) and `narrative.py` (`build_lesson`, `CLAIMS` C1–C8).
- [ ] 5. Lesson tests: `build_lesson` on a recorded results fixture validates; claims hold on the fixture; no numeric literal in prose/badges (numbers traced to `results`).

## Live Run (budgeted)
- [ ] `lab doctor` (gateway, aliases, pricing, TEI, pgvector).
- [ ] `lab estimate rag-hybrid-rerank` ≤ US$ 0.50 with the 1.5 safety factor.
- [ ] Probe: `lab run rag-hybrid-rerank --sample 5 --record-cassettes`; `lab report` → measured judge cost per answer; decide final `n` (60 default; up to 100 if cost allows).
- [ ] Full run; `lab report` (CIs, paired deltas, flagged pairs, spend); revise prose for any failing or noisy claim.
- [ ] `lab export rag-hybrid-rerank`; `make contract-check`; review the lesson JSON in the site preview.
- [ ] `lab publish rag-hybrid-rerank` (human decision).

## Verification & Polish
- [ ] Run full test suite and linters (`make lab-check`, `make contract-check`).
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
