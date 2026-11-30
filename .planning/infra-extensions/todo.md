# Todo: Infra extensions for lessons 1–9

## Preparation
- [ ] Commit the working-tree OpenCode Go switch (config, README, `.env.example`, `pricing.toml`, `models.toml`, tests) on its own, after `make infra-test` passes. Every lesson depends on it.
- [x] Pre-flight P1 (INF-1, OpenCode): `reasoning_effort: none` gives 0 reasoning tokens on all four Go chat models (decisions).
- [ ] Pre-flight P5 (INF-10): with `OPENROUTER_API_KEY`, confirm the BYOK provider slug, the reasoning-off parameter for `google/gemini-3.1-flash-lite`, that `allow_fallbacks: false` is honoured, and that `x-litellm-response-cost` is at list price. Record them in `infra/README.md`.
- [ ] Pre-flight P2 (INF-4/5): confirm that `x-litellm-attempted-fallbacks` and `x-litellm-model-group` are present after a timeout fallback on v1.111.1.
- [ ] Pre-flight P4 (INF-3): with `make ocr-up`, confirm the image digest, the `/health` path, the RapidOCR engine id and the layout model id reported by the server, and that `POST /v1/convert/file` honours `page_range` for a single page and `force_ocr`. Record them in `infra/README.md`.
- [ ] Pre-flight P3 (INF-6): confirm that `async_post_call_streaming_iterator_hook` can replace stream content on v1.111.1 (lesson 8 V4). If not, lab EXT-23 and a raising `post_call` guardrail replace the streaming hook.
- [ ] Pin the docling-serve-cpu v1.40.0 digest; measure its idle and converting memory.

## Implementation Steps (Inside-Out)
- [ ] 1. Derivers and unit tests: new `CheckSpec`s, `expected_aliases`, hang-stub behaviour test, guardrail helpers (phrase matcher, stream reassembly, canary detection).
- [ ] 2. `config.yaml`: INF-10 OpenRouter anchor, `chat-small-backup` and `chat-alt` (plus `pricing.toml`); INF-4 alias and fallback; INF-6 `disable_cooldowns`, guardrails block, comments.
- [ ] 3. `compose.yaml`: INF-2 TEI flags and comment fix; INF-3 `docling` (profile `ocr`); INF-5 `hang-stub`; litellm env and mounts.
- [ ] 4. `infra.mk`: `ocr-up` / `ocr-down`; INF-7 targets only if lesson 5's spike falls back.
- [ ] 5. `.env.example` (`OPENROUTER_API_KEY`), `gen-secrets.sh` (`L8_CANARY`), `README.md` (memory table, ocr workflow, OpenRouter rules).
- [ ] 6. Freeze the lesson 8 phrase list in its own commit **before** anyone opens the lesson 8 evaluation set.

## Verification & Polish
- [ ] `make infra-test`, `make infra-config`.
- [ ] `make infra-up && make infra-smoke`: every new check green, or `skipped` with a reason.
- [ ] `make ocr-up` → `docling.health` green → `make ocr-down` → `make infra-status` all healthy.
- [ ] Re-measure `tei-rerank` memory with `--max-client-batch-size 128` (expect ≈ 1.9 GiB, unchanged).
- [ ] Run /review-wap, and /security-audit-wap on `lesson8_guards.py` and the hang stub.
