# Todo: Lesson `evals-llm-judge-ci`

## Preparation
- [x] Lab framework merged (runner, export, custom `MetricSpec` aggregation, `HuggingFaceFiles`, `GatewayChatModel` with `with_structured_output`).
- [x] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1 (reasoning probe) and EXT-21 (core `pyarrow`, `eval` extra with `deepeval==4.3.6`); also EXT-19 (non-blocking; lesson uses local `format_value` helpers until EXT-19 lands).
- [x] Infra INF-1 merged: reasoning off on the `judge` and `chat-small` deployments; `lab doctor` shows zero reasoning tokens.
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §12 resolved by decisions; `state: confirmed`.
- [ ] `lab datasets fetch/lock evals-llm-judge-ci` at revision `bfc121155064afa2d81b5505682ffc0d96f4334c`.
- [x] `pricing.toml` has `gpt-6-luna` and `deepseek-v4.1-flash` at the 2026-11-30 prices.

## Implementation Steps (Inside-Out)
- [x] 1. Layer 1 + unit tests:
  - [x] `dataset.py`: parquet rows → `ArticleSample`, label rule, seeded pair
  - [x] `gate.py`: gate + `min_detectable_drop`
  - [x] `scoring.py`: count scores (+ round-trip test through the result store)
  - [x] `stats.py`: agreement, κ
  - [x] `metrics.py`: 6 `MetricSpec`s
- [x] 2. `templates.py` and `prompts.py` (naive prompt, GEval criteria, steps and rubric, summarizer v1/v2).
- [x] 3. `deepeval_model.py` + socket-guarded adapter test on `FakeGateway`.
- [x] 4. `variants.py` (6 variants, `estimate` per variant) and `__init__.py` `LESSON`; registry entry.
- [x] 5. `narrative.py`: scenes, exemplar selectors, `CLAIMS` (C6/C7 call `gate`), `build_lesson`; test on synthetic results.
- [ ] 6. Live calibration of costs: run `judge_faithfulness --sample 1` and confirm calls/item and template tokens; update `estimate`.
- [ ] 7. `lab estimate` ≤ $0.33 → full live run → `lab report` (CIs, judge error rate, GEval mode) → revise prose if a claim fails.
- [ ] 8. Write `gate_verdicts.json` from the **live** run (replace the synthetic CI fixture); record cassettes (≤ 5 articles per variant). `test_regression_gate.py` already asserts fail/pass shape.
- [ ] 9. `lab export` → `make contract-check` → `lab publish evals-llm-judge-ci` (orchestrator publishes; do not run publish from the lesson agent).

## Verification & Polish
- [x] Package unit/adapter/narrative/CI-gate tests green (`39 passed`, pinned-file integration skipped offline).
- [ ] `make lab-check` green once sibling lesson packages stop breaking `lab.lessons` imports.
- [ ] Verify all scenarios in `scenarios.md` (live scenarios 2–7 still need the measured run).
- [x] Prose review (offline): CI-replay disclosure, label rule 5.0 vs <= 3.0 stated, no invented live numbers in code paths.
- [ ] Run /review-wap after export.
