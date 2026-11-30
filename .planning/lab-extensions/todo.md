# Todo: Lab framework extensions for lessons 1–9

Order follows the lessons, so each lesson's blocking extensions land before it starts. Every item is test-first.

## Preparation
- [ ] Re-read `lab/src/lab/lesson_api.py`, `orchestration/context.py` and `orchestration/runner.py`; confirm the line references in spec §3 still hold.
- [x] Pre-flight (infra INF-1): `reasoning_effort: none` gives 0 reasoning tokens on `deepseek-v4.1-flash`, `glm-5.3-flash`, `kimi-k3.1-pro` and `gpt-6-luna` through OpenCode Go (decisions, verified live 2026-11-30).
- [x] Pre-flight (INF-10): the reasoning-off parameter for `google/gemini-3.1-flash-lite` on OpenRouter (`lab doctor --probe` live 2026-11-30: 0 reasoning tokens on `chat-alt` and `chat-small-backup`).
- [ ] Pre-flight (EXT-24): record Go's usage-limit 429 body and the `/v1/usage` response as fixtures. The `/v1/usage` response is recorded (`tests/unit/test_opencode_go.py`). The 429 body is not: the gateway reads `/v1/usage` on every 429 instead, and the body phrases are only a fallback.
- [ ] Pre-flight: confirm LiteLLM v1.111.1 reads `cache`, `disable_fallbacks`, `guardrails` and `metadata` from top-level body keys and not from `extra_body` (EXT-2).

## Implementation Steps (Inside-Out)

Built in the order of the implementation brief (groups), not the waves below. Progress:

- [x] Group 1: EXT-24 (sessions, allowance stop, surcharge windows, `--allow-peak`), EXT-1 (reasoning-off probe, report warning, `AliasConfig.reasoning` and `extra`), EXT-21 (all four extras and `pyarrow`), EXT-8 (`clock`, `files`, `reranker`, `postgres_url`).

- [x] Group 2: EXT-11 (`ctx.stage`, tool stages, `stage_latency_p`), EXT-12 (`ctx.unmeasured`), EXT-13 (`exact` vector stores), EXT-10 (cached-prompt estimates and the share warning), EXT-9 (`prepare_estimate`), EXT-7 (`lifespan`), EXT-6 (`slices`).

- [x] Group 3: EXT-2 (`proxy` on requests, contexts and the chat model), EXT-3 (`GatewayExpectations`, covered calls, `[gateway_demo]`, zero-priced hits, provenance notes), EXT-4 (`try_chat`, `GatewayError`, typed HTTP errors), EXT-5 (`extra_infos`, `Sample.dataset`, variant `strata`, per-stratum `default_sample`, polite `HttpFiles`).

- [x] Group 4: EXT-14 (`DocumentConverter`, `CachedConverter`, `lab convert`, `docling.health`, converter provenance), EXT-15 (`TracingPolicy`, deterministic sampling, `SampleRecord.traced`, NoopSpan flags `00`), EXT-16 (enrichment hook, `TraceReader`, E13, `lab enrich`), EXT-17 (`PromptRegistry`, `InMemoryPromptRegistry`, `LangfusePromptRegistry`, wired into Prepare/RunContext).

- [x] Group 5: EXT-18 (`lab/src/lab/retrieval/` tokenize/fusion/chunking + `keyword_index(k1, b, tokenizer)`), EXT-19 (prose helpers), EXT-20 (`source_paths` digests). EXT-22 skipped (pinned Ragas `FactualCorrectness` needs no embeddings). EXT-23 skipped (contingency only if lesson 8 V4 fails; not needed yet).

> **Lesson 1 is unblocked** (2026-11-30): its blocking extensions (EXT-24, EXT-1, EXT-21, EXT-8) are in, and `lab doctor --probe` passed live against the gateway.

> **Lessons 2, 4, 6 and 7 are unblocked** after group 2 (2026-11-30): every extension the spec marks blocking for them is in (lesson 2 still needs EXT-22 only if the pinned Ragas metric needs embeddings).

> **Lesson 8 is unblocked** after group 3 (2026-11-30), except for its live pre-flight (the EXT-2 pre-flight above, header names V1). **Lessons 3, 5 and 9 are unblocked** after group 4 (2026-11-30).

- [x] 1. Wave A (lessons 1–2): EXT-24 Go session header, quota stop and surcharge windows (first: no live call works without it); EXT-1 reasoning probe and alias fields; EXT-21 core `pyarrow` and the Ragas pin in `eval`; EXT-13 exact search; EXT-11 `ctx.stage` and `stage_latency_p`; EXT-12 `ctx.unmeasured`; EXT-8 `PrepareContext` additions (`files` first, then `clock`, `reranker`, `postgres_url`); EXT-9 prepare estimate; EXT-18 retrieval derivers and `keyword_index(k1, b, tokenizer)`; EXT-19 prose helpers; EXT-22 only if the pinned Ragas metric needs embeddings.
- [x] 2. Wave B (lessons 3–5): EXT-14 converter port, `CachedConverter`, `lab convert`, `docling.health`; EXT-21 `docs` and `deepeval==4.3.6` in `eval`; EXT-15 tracing policy; EXT-16 enrichment, `TraceReader`, E13, `lab enrich`; EXT-17 `PromptRegistry`.
- [x] 3. Wave C (lessons 6–7): EXT-7 lifespan; EXT-10 cached estimates; EXT-6 slices; EXT-21 `agents`; EXT-20 source digests.
- [x] 4. Wave D (lessons 8–9): EXT-2 proxy params; EXT-3 gateway expectations; EXT-4 `try_chat`; EXT-5 composite datasets, strata, per-stratum sizes, polite `HttpFiles`; EXT-23 only if lesson 8 V4 fails.
- [x] 5. Update `lab/README.md`: the prepare selection rule, the `lab convert` and ocr workflow, `lab enrich`, gateway expectations.

## Verification & Polish
- [x] `make lab-check` green; the demo lesson's fake run, replay and export are unchanged.
- [ ] Verify all scenarios in scenarios.md.
- [ ] Run /review-wap.
