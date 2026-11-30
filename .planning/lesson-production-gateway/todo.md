# Todo: Lesson `production-gateway`

## Preparation
- [ ] Grill the open questions in `spec.md` §14; set `state: confirmed`.
- [ ] Get LCR-1 (gateway expectations), LCR-3 (composite dataset + strata) and LCR-7 (ordered execution) accepted into `.planning/lab/spec.md`; they block this lesson.
- [ ] Get infra CRs I1–I6 accepted into `.planning/infra/spec.md` (aliases per decisions.md, `demo-slow-primary`, cooldowns off, guardrails mount, no global injection callback, smoke additions).
- [ ] V1: confirm the header names on LiteLLM v1.111.1: `x-litellm-attempted-fallbacks`, `x-litellm-model-id`, `x-litellm-cache-key`, `x-litellm-response-cost`. Also confirm that `response.model` is the served upstream after a fallback.
- [ ] V2: confirm that per-request `disable_fallbacks: true` and `cache.namespace` work through `extra_body` on the proxy.
- [ ] V3: confirm that `10.255.255.1` hangs (and does not refuse) from inside the LiteLLM container on Docker Desktop. Otherwise add a tiny "accept and never answer" stub service.
- [ ] V4: confirm that `async_post_call_streaming_iterator_hook` can replace stream content on v1.111.x. Otherwise switch guard variants to non-streaming (LCR-12) with a raising `post_call` guardrail.
- [ ] V5: confirm that streamed responses are written to and served from the Redis cache, and that streamed usage from `muse-wonder-1.0` is reported through the chat-completions translation.
- [ ] V6: doctor probe for reasoning tokens on `chat-small-backup` (spec §7.3).
- [ ] Freeze the heuristic phrase list in `infra/litellm/guardrails/lesson8_guards.py` (port of LiteLLM's MIT heuristic keywords, attributed) **before** opening the evaluation set; commit it on its own.
- [ ] Generate `L8_CANARY` into `.env`; document it in `.env.example`.
- [ ] `lab datasets fetch|lock production-gateway` for both HF repos at the pinned shas.

## Implementation Steps (Inside-Out)
- [ ] 1. Layer 1: `traffic.py` (stream, repeat share) and `eval_set.py`, with tests (seed stability, no overlap, 100/56 counts).
- [ ] 2. Layer 1: `canary.py` with tests (spaced, reversed, case; no false hit on partial matches).
- [ ] 3. Layer 1: `scoring.py` + `metrics.py` (benign-answered latency, precision/recall with null rules, served-model cost), with tests.
- [ ] 4. Infra: `lesson8_guards.py` (`InjectionHeuristic`, `CanaryOutputGuard`) + `infra/tests/test_lesson8_guards.py` on the pure helpers.
- [ ] 5. Layer 2: `variants.py` (`GatewayVariant` params, classifier path, error-to-output mapping), with FakeGateway tests for refused, 400, fallback header and cache header.
- [ ] 6. Layer 2: `LESSON` with strata, gateway expectations and `source_paths`; registry entry.
- [ ] 7. `scenes.py` + `narrative.py` per `narrative.md`; `CLAIMS` C1–C12; badge length asserts.
- [ ] 8. Fixtures (10 deepset + 5 Gandalf rows + `ATTRIBUTION.md`), recorded results, `test_build_lesson`.

## Live runs
- [ ] `make infra-up && make infra-smoke` (including the I6 checks), then `lab doctor`.
- [ ] Probe `lab run production-gateway --variants fallback --sample 5 --max-usd 0.05`; apply the §7.3 gate.
- [ ] Full run `lab run production-gateway --max-usd 0.50 --record-cassettes`.
- [ ] `lab report`: served models per variant, fallback counts, cache hit pattern against the stream, confusion matrix per guard, misclassified examples.
- [ ] `lab export production-gateway`; check that `provenance.notes` discloses the demo scenarios.

## Verification & Polish
- [ ] `make lab-check`, `make contract-check`, infra tests.
- [ ] Verify all scenarios in `scenarios.md`, including scenario 8 (no leakage into lessons 1–7: re-run one cassette replay of lesson 1).
- [ ] Site preview: broken link in steps 2–4, the proxy group box, the output-guard return path in step 9.
- [ ] Run /review-wap (including the phrase-list-before-eval-set ordering) and /security-audit-wap on the guardrail module; `lab publish` after human acceptance.
