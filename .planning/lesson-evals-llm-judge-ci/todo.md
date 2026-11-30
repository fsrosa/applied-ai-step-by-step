# Todo: Lesson `evals-llm-judge-ci`

## Preparation
- [ ] Lab framework merged (runner, export, custom `MetricSpec` aggregation, `HuggingFaceFiles`, `GatewayChatModel` with `with_structured_output`).
- [ ] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1 (reasoning probe) and EXT-21 (core `pyarrow`, `eval` extra with `deepeval==4.3.6`); also EXT-19.
- [ ] Infra INF-1 merged: reasoning off on the `judge` and `chat-small` deployments; `lab doctor` shows zero reasoning tokens.
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §12 resolved by decisions; `state: confirmed`.
- [ ] `lab datasets fetch/lock evals-llm-judge-ci` at revision `bfc121155064afa2d81b5505682ffc0d96f4334c`.
- [ ] `pricing.toml` has `gpt-6-luna` and `deepseek-v4.1-flash` at the 2026-11-30 prices.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 + unit tests:
  - [ ] `dataset.py`: parquet rows → `ArticleSample`, label rule, seeded pair
  - [ ] `gate.py`: gate + `min_detectable_drop`
  - [ ] `scoring.py`: count scores (+ round-trip test through the result store)
  - [ ] `stats.py`: agreement, κ
  - [ ] `metrics.py`: 6 `MetricSpec`s
- [ ] 2. `templates.py` and `prompts.py` (naive prompt, GEval criteria, steps and rubric, summarizer v1/v2).
- [ ] 3. `deepeval_model.py` + socket-guarded adapter test on `FakeGateway`.
- [ ] 4. `variants.py` (6 variants, `estimate` per variant) and `__init__.py` `LESSON`; registry entry.
- [ ] 5. `narrative.py`: scenes, exemplar selectors, `CLAIMS` (C6/C7 call `gate`), `build_lesson`; test on synthetic results.
- [ ] 6. Live calibration of costs: run `judge_faithfulness --sample 1` and confirm calls/item and template tokens; update `estimate`.
- [ ] 7. `lab estimate` ≤ $0.33 → full live run → `lab report` (CIs, judge error rate, GEval mode) → revise prose if a claim fails.
- [ ] 8. Write `gate_verdicts.json` from the run; add `test_regression_gate.py`; record cassettes (≤ 5 articles per variant).
- [ ] 9. `lab export` → `make contract-check` → `lab publish evals-llm-judge-ci`.

## Verification & Polish
- [ ] `make lab-check` (includes the CI gate test) and `make contract-check` green.
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Prose review: CI-replay disclosure, label rule stated, no invented numbers.
- [ ] Run /review-wap.
