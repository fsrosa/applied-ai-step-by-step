# Todo: Lesson `structured-outputs-tool-calling`

## Preparation
- [ ] Lab framework merged (runner, export, `metric_defs`, `authoring`, `HuggingFaceFiles`, `InMemoryVectorStore`, doctor probes).
- [ ] Lab EXT-24 (Go session header, quota stop), EXT-1 (reasoning probe), EXT-8 (`pctx.files`) merged; EXT-9 and EXT-19 if available (`.planning/lab-extensions/`).
- [ ] Infra INF-1: reasoning off on `chat-small`; `lab doctor` shows 0 reasoning tokens and reports `json_schema` strict as accepted / rejected / not enforced. The probe must test enforcement with an enum-violation prompt.
- [ ] `lab datasets fetch/lock structured-outputs-tool-calling` at revision `61fc0608…`; commit `datasets.lock.toml`.
- [x] `pricing.toml` (version `2026-11-30-go`) has `deepseek-v4.1-flash` (0.15 / 0.003 / 0.60) and `qwen3-embedding-8b` (0.01).

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 derivers + unit tests on real BFCL fixture rows:
  - [ ] `dataset.py` (JSONL parse, type mapping, mangling, strict-expressible filter, full 957-function pool from the pinned files)
  - [ ] `validation.py` (validator factory, messages)
  - [ ] `schemas.py` (strict schema, `anyOf` for multiple, tool specs)
  - [ ] `tools.py` (distractors from the full pool, stub executor)
  - [ ] `parsing.py`, `scoring.py` (BFCL AST subset; `off_spec`, `retried`)
  - [ ] `metrics.py` (7 `MetricSpec`s; `schema_violation_rate = rate("off_spec", True)`)
- [ ] 2. Layer 2: `variants.py` (7 variants with `estimate_fn`), `prepare.py` (embeddings cached by text hash, `prepare_estimate`), `__init__.py` `LESSON`, registry entry.
- [ ] 3. Fake-gateway integration test: one sample per variant end to end (retry path, tool loop, shortlist); `test_tool_set_is_identical_for_sample_10_and_sample_120`.
- [ ] 4. `narrative.py`: scene builders per step, exemplar selectors, `CLAIMS`, `build_lesson` (step 4 wording from the recorded `json_schema_accepted`); test against a synthetic results fixture.
- [ ] 5. Live smoke: `lab estimate` → `lab run --sample 10` → inspect Langfuse traces and `lab report`.
- [ ] 6. Full live run (n = 100, or n = 80 if prices changed; outside Go's 2× windows) → `lab report` (check CIs, retry rate, cache share) → revise prose if any claim fails.
- [ ] 7. Record cassettes (≤ 5 samples per variant) and the results fixture; add replay test.
- [ ] 8. `lab export` → `make contract-check` → `lab publish structured-outputs-tool-calling`.

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify every scenario in `scenarios.md`.
- [ ] Prose review: direct tone, no invented numbers, stub disclosure present, English.
- [ ] Run /review-wap.
