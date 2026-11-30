# Todo: Lesson `rag-hybrid-rerank`

## Preparation
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §12 resolved; `state: confirmed`.
- [ ] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1, EXT-11, EXT-12, EXT-13; also EXT-8, EXT-9, EXT-18, EXT-19, EXT-21; EXT-22 only if the pinned answer metric needs embeddings.
- [ ] Infra extensions merged (`.planning/infra-extensions/`): INF-1 (reasoning off), INF-2 (TEI 128 + auto-truncate).
- [ ] `lab datasets fetch rag-hybrid-rerank` + `lab datasets lock` (pin revision `8a845907…`, verify CC-BY-2.5 from card metadata, record sha256).
- [x] Prices for `deepseek-v4.1-flash`, `gpt-6-luna`, `qwen3-embedding-8b` are already in `lab/config/pricing.toml`.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 derivers + unit tests: `retrieval/fusion.py` (RRF), `retrieval/tokenize.py` (BM25 tokens), `text.py` (df table, rare terms), `dataset.py` parsing + corpus construction, `prompts.py`, `scoring.py`, `slices.py`, `metrics.py` (`only_if_generated`).
- [ ] 2. Commit the 10-question BioASQ fixture subset + `ATTRIBUTION.md`; scoring and rare-term tests run on it.
- [ ] 3. Layer 2: `prepare.py` (embed + upsert 6,081 abstracts with exact-search collection, build BM25, df table; artifact cache), `variants.py` (5 variants, `ctx.stage("retrieval")`, concurrent legs, judge inside `ctx.unmeasured()`), `judge.py` (Ragas faithfulness + pinned answer metric via judge role), `__init__.py` (`LESSON`), registry entry.
- [ ] 4. `scenes.py` (7 pure scene builders from narrative.md, measured badges/payloads) and `narrative.py` (`build_lesson`, `CLAIMS` C1–C8).
- [ ] 5. Lesson tests: `build_lesson` on a recorded results fixture validates; claims hold on the fixture; no numeric literal in prose/badges (numbers traced to `results`).

## Live Run (budgeted)
- [ ] `lab doctor` (gateway, aliases, pricing, TEI, pgvector).
- [ ] `lab estimate rag-hybrid-rerank` ≤ US$ 0.50 with the 1.5 safety factor.
- [ ] Probe: `lab run rag-hybrid-rerank --sample 5 --record-cassettes`; `lab report` → measured judge cost per answer; decide final `n` (60 default; up to 100 if cost allows).
- [ ] Full run; `lab report` (CIs, overlapping pairs, spend); revise prose for any failing or noisy claim.
- [ ] `lab export rag-hybrid-rerank`; `make contract-check`; review the lesson JSON in the site preview.
- [ ] `lab publish rag-hybrid-rerank` (human decision).

## Verification & Polish
- [ ] Run full test suite and linters (`make lab-check`, `make contract-check`).
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run `/review-wap`.
