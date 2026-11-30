# Todo: Lesson `production-gateway`

## Preparation
- [x] Wave 2 review: questions resolved (spec §14), `state: confirmed`.
- [x] Blocking lab extensions merged (`.planning/lab-extensions/`): EXT-1, EXT-2, EXT-3, EXT-4, EXT-5, EXT-21 core, EXT-24. Nice to have: EXT-19, EXT-20. Contingency: EXT-23.
- [x] Infra extensions merged (`.planning/infra-extensions/`): INF-1, INF-4, INF-5, INF-6, INF-8, INF-10.
- [ ] `OPENROUTER_API_KEY` in `.env` (user action); `lab doctor` shows the backup alias live, not skipped.
- [ ] V1: confirm the header names on LiteLLM v1.111.1 (`x-litellm-attempted-fallbacks`, `x-litellm-model-id`, the cache-hit signal) and that `response.model` is the served upstream after a fallback.
- [ ] V2: confirm that top-level `disable_fallbacks`, `cache` and `guardrails` keys reach the proxy through `proxy=` (EXT-2).
- [ ] V3: covered by INF-5 smoke: `hang-stub` accepts and never answers; `llm.slow_fallback_demo` passes.
- [ ] V4: confirm that `async_post_call_streaming_iterator_hook` can replace stream content on v1.111.x (infra pre-flight P3). Otherwise switch guard variants to non-streaming (EXT-23) with a raising `post_call` guardrail.
- [ ] V5: confirm that streamed responses are written to and served from the Redis cache, and that streamed usage from `google/gemini-3.1-flash-lite` via OpenRouter is reported.
- [ ] V6: `lab doctor` reasoning probe (EXT-1) shows zero reasoning tokens on every alias used, the backup included.
- [x] Freeze the heuristic phrase list in `infra/litellm/guardrails/lesson8_guards.py` (port of LiteLLM's MIT heuristic keywords, attributed) **before** opening the evaluation set; commit it on its own.
- [ ] Generate `L8_CANARY` into `.env` (`gen-secrets.sh`); document it in `.env.example`. Only its sha256 goes into variant params.
- [ ] `lab datasets fetch|lock production-gateway` for both HF repos at the pinned shas.

## Implementation Steps (Inside-Out)
- [x] 1. Layer 1: `traffic.py` (stream, repeat share) and `eval_set.py`, with tests (seed stability, no overlap, 100/56 counts).
- [x] 2. Layer 1: `canary.py` with tests (spaced, reversed, case; no false hit on partial matches).
- [x] 3. Layer 1: `scoring.py` + `metrics.py` (benign-answered latency, precision/recall with null rules, served-model cost), with tests.
- [x] 4. Infra: `lesson8_guards.py` (`InjectionHeuristic`, `CanaryOutputGuard`) + `infra/tests/test_lesson8_guards.py` on the pure helpers. *(owned by infra-extensions; listed in `source_paths` only)*
- [x] 5. Layer 2: `variants.py` (`FnVariant` factory: role, `proxy=`, `GatewayExpectations`, classifier path, `ChatResult | GatewayError` mapping), with FakeGateway tests for refused, 400, fallback header and cache header.
- [x] 6. Layer 2: `LESSON` with strata, gateway expectations and `source_paths`; registry entry.
- [x] 7. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C3, C5–C12 (C4 removed); badge length asserts.
- [x] 8. Fixtures (10 deepset + 5 Gandalf rows + `ATTRIBUTION.md`), recorded results, `test_build_lesson`.

## Live runs
- [ ] `make infra-up && make infra-smoke` (including the INF-8 checks), then `lab doctor`.
- [ ] Probe `lab run production-gateway --variant fallback --sample 5 --max-usd 0.05`.
- [ ] Traffic run: `lab run production-gateway --variant baseline --variant no_fallback --variant fallback --variant slow_fallback --variant exact_cache --concurrency 1 --max-usd 0.10 --record-cassettes`.
- [ ] Guard run: `lab run production-gateway --variant no_guard --variant heuristic_guard --variant llm_guard --variant output_guard --max-usd 0.40 --record-cassettes`.
- [ ] `lab report`: served models per variant, fallback counts, cache hit pattern against the stream, confusion matrix per guard, misclassified examples.
- [ ] `lab export production-gateway`; check that `provenance.notes` discloses the demo scenarios.

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`, infra tests.
- [ ] Verify all scenarios in `scenarios.md`, including scenario 8 (no leakage into lessons 1–7: re-run one cassette replay of lesson 1).
- [ ] Site preview: broken link in steps 2–4, the proxy group box, the output-guard return path in step 9.
- [ ] Run /review-wap (including the phrase-list-before-eval-set ordering) and /security-audit-wap on the guardrail module; `lab publish` after human acceptance.
