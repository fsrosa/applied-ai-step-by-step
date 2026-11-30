# Todo: Infra extensions for lessons 1–9

## Preparation
- [x] Commit the working-tree OpenCode Go switch (config, README, `.env.example`, `pricing.toml`, `models.toml`, tests) on its own, after `make infra-test` passes. Every lesson depends on it. (Done in the OpenCode Go migration commits.)
- [x] Pre-flight P1 (INF-1, OpenCode): `reasoning_effort: none` gives 0 reasoning tokens on all four Go chat models (decisions). Re-checked by smoke `llm.reasoning_off`.
- [x] Pre-flight P5 (INF-10): with `OPENROUTER_API_KEY`, confirm the BYOK provider slug, the reasoning-off parameter for `google/gemini-3.1-flash-lite`, that `allow_fallbacks: false` is honoured, and that `x-litellm-response-cost` is at list price. Record them in `infra/README.md`. (Slug `google-ai-studio`, `reasoning_effort: none`; recorded under "Gateway aliases".)
- [x] Pre-flight P2 (INF-4/5): confirm that `x-litellm-attempted-fallbacks` and `x-litellm-model-group` are present after a timeout fallback on v1.111.1. (Both present; smoke `llm.slow_fallback_demo` asserts them.)
- [x] Pre-flight P4 (INF-3): with `make ocr-up`, confirm the image digest, the `/health` path, the RapidOCR engine id and the layout model id reported by the server, and that `POST /v1/convert/file` honours `page_range` for a single page and `force_ocr`. Record them in `infra/README.md`. (`ocr_preset=rapidocr`, `auto` selects it; layout `docling_layout_default`; recorded under "Docling".)
- [x] Pre-flight P3 (INF-6): confirm that `async_post_call_streaming_iterator_hook` can replace stream content on v1.111.1 (lesson 8 V4). If not, lab EXT-23 and a raising `post_call` guardrail replace the streaming hook. (It can; smoke `llm.output_guard_opt_in`. Lab EXT-23 is not needed for this.)
- [x] Pin the docling-serve-cpu v1.40.0 digest; measure its idle and converting memory. (`sha256:b41479e5…`; 0.85 GiB idle, 2.0 GiB peak.)

## Implementation Steps (Inside-Out)
- [x] 1. Derivers and unit tests: new `CheckSpec`s, `expected_aliases`, hang-stub behaviour test, guardrail helpers (phrase matcher, stream reassembly, canary detection). (No hang-stub test: see step 3.)
- [x] 2. `config.yaml`: INF-10 OpenRouter anchor, `chat-small-backup` and `chat-alt` (plus `pricing.toml`); INF-4 alias and fallback; INF-6 `disable_cooldowns`, guardrails block, comments.
- [x] 3. `compose.yaml`: INF-2 TEI flags and comment fix; INF-3 `docling` (profile `ocr`); litellm env and mounts. INF-5 `hang-stub` **skipped**: `192.0.2.1` neither answers nor refuses inside Docker Desktop's network (6 s, checked), so `LITELLM_DEMO_SLOW_API_BASE` points there.
- [x] 4. `infra.mk`: `ocr-up` / `ocr-down`. They no longer stop Langfuse and TEI (decisions: 15.6 GiB Docker); the stop command for a small VPS is a comment in `infra.mk`. INF-7 **deferred**: lesson 5's spike has not run; the design stays in `spec.md`.
- [x] 5. `.env.example` (`OPENROUTER_API_KEY`, `LITELLM_DEMO_SLOW_API_BASE`, `L8_CANARY`, `DOCLING_URL`), `gen-secrets.sh` (`L8_CANARY`), `README.md` (memory table, ocr workflow, OpenRouter rules, lesson-8 guardrails).
- [x] 6. Freeze the lesson 8 phrase list in its own commit **before** anyone opens the lesson 8 evaluation set.

## Verification & Polish
- [x] `make infra-test`, `make infra-config` (with and without `--profile ocr`).
- [x] `make infra-up && make infra-smoke`: every new check green, or `skipped` with a reason. (33/33 with Docling up; `docling.health` skips without the profile.)
- [x] `make ocr-up` → `docling.health` green → `make ocr-down` → `make infra-status` all healthy.
- [x] Re-measure `tei-rerank` memory with `--max-client-batch-size 128` (expect ≈ 1.9 GiB, unchanged). (1.92 GiB.)
- [ ] Run /review-wap, and /security-audit-wap on `lesson8_guards.py` (no hang stub was built).
