# Todo: Lesson `observability-langfuse`

## Preparation
- [ ] Infra up (Langfuse v4.88, LiteLLM with `langfuse_otel`, `traceparent` honoured), with `model_info` prices for `deepseek-v4.1-flash` (CR-I1).
- [ ] Lab framework: CR-L7 (tracing ownership, OTel-context `traceparent`), CR-L8 (enrichment hook + `TraceReader`), CR-L9 (`langfuse>=5,<6`), CR-L2 (reasoning off).
- [ ] **Spike Q1** (≤ 1 h, a few cents): one request with LiteLLM + metadata prompt fields. Does the gateway generation show `promptName`/`promptVersion` in Langfuse? Decide native vs fallback (CR-I2).
- [ ] **Spike Q2/Q3**: confirm the read-back endpoint fields on v4.88 OpenAPI; test two SDK clients with different `sample_rate` in one process; confirm the `update_prompt` signature in SDK v5.
- [ ] `lab datasets fetch/lock observability-langfuse` at revision `1846984189f2bc0ac51c6fc3a600fa9e1714e0c6`.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1 + unit tests:
  - [ ] `dataset.py` (labels, ids, quirks)
  - [ ] `prompts.py` (texts, `content_sha`)
  - [ ] `parsing.py`
  - [ ] `trace_shape.py` (on recorded real API responses saved during the spike)
  - [ ] `is_sampled`
  - [ ] `scoring.py`, `metrics.py` (8 specs)
- [ ] 2. `app.py` with tracing strategies + fake-gateway tests (span tree, `traceparent` on/off).
- [ ] 3. `prepare.py` (idempotent registry) + fake registry test.
- [ ] 4. `enrich.py` with polling + fake `TraceReader` test; `variants.py` (5 variants with `estimate`); `__init__.py` `LESSON`; registry; `models.toml` lesson roles.
- [ ] 5. `narrative.py` (scenes, selectors, `CLAIMS`, generated sentences) + test on synthetic results.
- [ ] 6. Live: one sample per variant, check in the Langfuse UI, then `lab estimate` ≤ $0.33, full run (n = 200), `lab report` (ingestion delay, orphan share, cost deviation), revise prose if a claim fails.
- [ ] 7. Record cassettes (≤ 5 per variant), results + enrichment fixtures, trace JSON fixtures.
- [ ] 8. `lab export` → `make contract-check` → `lab publish observability-langfuse`.

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify all scenarios in `scenarios.md`.
- [ ] Prose review: no "time to diagnose" claim; version-pinning note; numbers interpolated.
- [ ] Run /review-wap.
