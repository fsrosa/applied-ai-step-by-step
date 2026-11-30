# Todo: Lesson `structured-outputs-tool-calling`

## Preparation
- [ ] Lab framework merged (runner, export, `metric_defs`, `authoring`, `HuggingFaceFiles`, `InMemoryVectorStore`, doctor probes).
- [ ] Resolve spec §12 Q1 (reasoning off) and Q2 (strict support) with `lab doctor` against the live gateway.
- [ ] Decide CR-L1 (`pinned_sample_ids`) and CR-L2 (alias extras) with the lab owner.
- [ ] `lab datasets fetch/lock structured-outputs-tool-calling` at revision `61fc0608…`; commit `datasets.lock.toml`.
- [ ] Confirm `pricing.toml` has `deepseek-v4.1-flash` (0.12 / 0.0024 / 0.48, promo flag) and `bge-m3` (0.01).

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 derivers + unit tests on real BFCL fixture rows:
  - [ ] `dataset.py` (JSONL parse, type mapping, mangling, strict-expressible filter)
  - [ ] `validation.py` (validator factory, messages)
  - [ ] `schemas.py` (strict schema, `anyOf` for multiple, tool specs)
  - [ ] `tools.py` (distractors, stub executor)
  - [ ] `parsing.py`, `scoring.py` (BFCL AST subset)
  - [ ] `metrics.py` (7 `MetricSpec`s)
- [ ] 2. Layer 2: `variants.py` (7 variants with `estimate`), `prepare.py`, `__init__.py` `LESSON`, registry entry.
- [ ] 3. Fake-gateway integration test: one sample per variant end to end (retry path, tool loop, shortlist).
- [ ] 4. `narrative.py`: scene builders per step, exemplar selectors, `CLAIMS`, `build_lesson`; test against a synthetic results fixture.
- [ ] 5. Live smoke: `lab estimate` → `lab run --sample 10` → inspect Langfuse traces and `lab report`.
- [ ] 6. Full live run (n = 120, or n = 80 if prices changed) → `lab report` (check CIs, retry rate, cache share) → revise prose if any claim fails.
- [ ] 7. Record cassettes (≤ 5 samples per variant) and the results fixture; add replay test.
- [ ] 8. `lab export` → `make contract-check` → `lab publish structured-outputs-tool-calling`.

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify every scenario in `scenarios.md`.
- [ ] Prose review: direct tone, no invented numbers, stub disclosure present, English.
- [ ] Run /review-wap.
