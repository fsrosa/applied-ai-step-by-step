# Todo: Lesson `observability-langfuse`

## Preparation
- [x] Grilled in wave 2 (`.planning/review-wave2.md`); spec §13 resolved; `state: confirmed`.
- [ ] Infra up (Langfuse v4.88, LiteLLM with `langfuse_otel`, `traceparent` honoured); `model_info` prices already match `pricing.toml`; INF-1 reasoning off.
- [x] Lab extensions merged (`.planning/lab-extensions/`): blocking EXT-24, EXT-1, EXT-11, EXT-15, EXT-16, EXT-17; also EXT-19.
- [ ] **Spike Q1** (≤ 1 h, a few cents): one request through LiteLLM with the prompt reference in top-level `metadata` (needs EXT-2, or a raw `httpx` call for the spike). Does the gateway generation show `promptName`/`promptVersion` in Langfuse? If yes: native (EXT-2 becomes blocking). If no: `LAB_TRACING_GENERATIONS=lab` plus INF-7 for this lesson's run.
- [ ] **Spike Q2**: confirm `promptName`, `promptVersion` and cost per observation on `GET /api/public/v2/observations?traceId=` (v4.88); confirm the `update_prompt` signature in SDK v5; save the responses as `trace_shape` fixtures.
- [ ] `lab datasets fetch/lock observability-langfuse` at revision `1846984189f2bc0ac51c6fc3a600fa9e1714e0c6`.

## Implementation Steps (Inside-Out)
- [x] 1. Layer 1 + unit tests:
  - [x] `dataset.py` (labels, ids, quirks)
  - [x] `prompts.py` (texts, hashes in `params`)
  - [x] `parsing.py`
  - [x] `trace_shape.py` (on recorded real API responses saved during the spike)
  - [x] (sampling rule is the lab's, EXT-15; the lesson only tests the share)
  - [x] `scoring.py`, `metrics.py` (8 specs)
- [x] 2. `app.py` with `ctx.stage` blocks + fake-gateway tests (span tree, stage `traceparent`, off and unsampled flags).
- [x] 3. `prepare.py` (`pctx.prompts.ensure`) + `InMemoryPromptRegistry` idempotence test.
- [x] 4. `enrich.py` (`Enrichment` over the fake `TraceReader`); `variants.py` (5 variants with `estimate`); `__init__.py` `LESSON`; registry; `models.toml` lesson roles.
- [x] 5. `narrative.py` (scenes, selectors, `CLAIMS`, generated sentences) + test on synthetic results.
- [ ] 6. Live: one sample per variant, check in the Langfuse UI, then `lab estimate` ≤ $0.33, full run (n = 200), `lab report` (ingestion delay, orphan share, cost deviation), revise prose if a claim fails.
- [ ] 7. Record cassettes (≤ 5 per variant), results + enrichment fixtures, trace JSON fixtures.
- [ ] 8. `lab export` → `make contract-check` → `lab publish observability-langfuse`.

## Verification & Polish
- [x] Lesson package tests green (`pytest tests/lessons/observability_langfuse/` — 28 passed).
- [ ] `make lab-check` and `make contract-check` green (after live export).
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Prose review: no "time to diagnose" claim; version-pinning note; numbers interpolated.
- [ ] Run /review-wap.
