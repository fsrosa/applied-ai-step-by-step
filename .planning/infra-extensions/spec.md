---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Infra extensions for lessons 1–9

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins on conflict), the implemented infra in `infra/` (verified 2026-11-30: `compose.yaml`, `litellm/config.yaml`, `infra.mk`, `tools/derivers.py`, `tools/probes.py`, `README.md`, including the **uncommitted** OpenCode Go switch in the working tree) and the lesson plans. This plan consolidates every infra request from the nine lesson plans, plus the second provider from decisions, into **INF-1 … INF-10**. The lesson plans cite these ids.

## 1. Summary & Goals

The stack as built already covers most lessons. The gaps are:
- reasoning-off settings per deployment;
- TEI request limits for deep rerank lists;
- Docling for one-off ingestion;
- lesson 8's slow primary, cooldowns and guardrails;
- a switch to run LiteLLM without its Langfuse callback, needed only if lesson 5's spike falls back;
- OpenRouter as the second provider, with `chat-small-backup` and `chat-alt` on `google/gemini-3.1-flash-lite` (decisions, 2026-11-30).

Every change is opt-in or inert for lessons that do not use it. Smoke checks cover each new feature.

### 1.1 Already satisfied (no change)

| Request | Where it is already done |
|---|---|
| OpenCode Go provider (base URL, `User-Agent: applied-ai-lab/0.1`, `x-opencode-session` forwarding via `forward_client_headers_to_llm_api`), Go list prices in `model_info`, `embed` = `qwen3-embedding-8b` with `dimensions: 1024` (decisions) | working tree, **uncommitted** at review time: `infra/litellm/config.yaml`, `infra/README.md`, `.env.example`, `lab/config/pricing.toml` (`2026-11-30-go`), `lab/config/models.toml`. Must be committed before any lesson runs. |
| Aliases for lessons 1–7 and 9, `model_info` prices (L5 CR-I1) | `infra/litellm/config.yaml` |
| `demo-broken-primary` (refused port `http://127.0.0.1:9/v1`, `num_retries: 0`, fallback to `chat-small-backup`) | `config.yaml` |
| Opt-in Redis cache (`mode: default_off`); `x-litellm-cache-key` present only on hits | `config.yaml`, `README.md` |
| Guardrails mount `./litellm/guardrails:/app/guardrails:ro` | `compose.yaml` line 230 (directory empty) |
| Fallback and cache smoke checks (`llm.fallback_demo`, `llm.cache_opt_in`) | `tools/derivers.py` `CHECKS` |
| Never enable `detect_prompt_injection` globally (L8 I5) | not enabled; INF-6 adds the config comment |
| No LiteLLM database (decisions) | none configured |

## 2. Changes

### INF-1 Reasoning off per deployment (all lessons; pairs with lab EXT-1)
- **OpenCode deployments: done in the working tree.** The `x-chat` anchor sets `reasoning_effort: none` on every OpenCode chat deployment (decisions "Reasoning off", verified to give 0 reasoning tokens on all four Go chat models). `demo-slow-primary` (INF-4) inherits it through the anchor.
- **OpenRouter deployments (INF-10):** set the reasoning-off parameter that OpenRouter accepts for `google/gemini-3.1-flash-lite` in their own `litellm_params`, confirmed by the pre-flight.
- Because the setting is per deployment, a lesson 8 fallback from a DeepSeek alias to the Gemini backup uses the backup's own parameter. A lab-side extra would be forwarded unchanged to the backup.
- `drop_params: false` stays. An unsupported parameter fails loudly in the smoke test instead of being dropped.
- Smoke (still missing): `llm.reasoning_off` (requires LLM): one short call per chat alias asserts `usage.completion_tokens_details.reasoning_tokens` is 0 or absent.

### INF-2 TEI request limits (lessons 2, 9)
- `tei-rerank` command: `--max-client-batch-size 128` (was 64) and `--auto-truncate`.
- Why 128: lesson 2 reranks a fused depth of 100 in one request. The client batch size is a per-request input limit. Compute batching stays bounded by `--max-batch-tokens 2048`, so the measured 1.9 GiB footprint is unchanged (re-measured in the todo).
- Why auto-truncate: bge-reranker-base has a 512-token limit. A BioASQ abstract (~450 tokens) plus a question, or a 450-token Qasper section plus a question, can exceed it. That would return a 4xx, which the lab treats as a crash.
- Correct the comment in `compose.yaml`: requests with more inputs than `--max-client-batch-size` are **refused** (HTTP 413/422), not queued.
- Smoke: `rerank.batch_128` sends 128 short documents through the gateway and expects 128 scores. `rerank.long_pair` sends one 700-token document and expects a score, not an error.

### INF-3 Docling under the opt-in profile `ocr` (lessons 3, 9; decisions)
- Service `docling` in `compose.yaml`:
  - image `ghcr.io/docling-project/docling-serve-cpu:v1.40.0`, pinned by digest in the todo;
  - `profiles: ["ocr"]`;
  - port `127.0.0.1:5001:5001`;
  - memory limit `4g`;
  - env `DOCLING_SERVE_ENABLE_UI=false`;
  - healthcheck `GET /health`;
  - model cache volume `./data/docling:/opt/app-root/src/.cache`.
- RapidOCR is the OCR engine (decisions). Layout and OCR model ids are recorded by the lab per conversion (lab EXT-14).
- `infra.mk` targets:
  - `ocr-up`: `docker compose stop langfuse-web langfuse-worker langfuse-clickhouse langfuse-minio langfuse-redis langfuse-postgres tei-rerank` (the Langfuse stack plus TEI, per decisions), then `docker compose --profile ocr up -d docling`, then wait for health.
  - `ocr-down`: `docker compose --profile ocr stop docling`, then `docker compose up -d` for the stopped services, then wait for health.
  - LiteLLM, its Redis cache and `lab-postgres` stay up. LiteLLM does not depend on Langfuse.
  - Lab use while `ocr` is up: **only** `lab convert <lesson>` (lab EXT-14). `lab run` happens after `ocr-down`.
- `.env.example`: `DOCLING_URL=http://127.0.0.1:5001`.
- Smoke: `docling.health`, planned only when the `docling` container is running (otherwise `skipped`). It converts one bundled one-page PDF and checks for non-empty text.
- `infra/README.md`: memory table with the docling row, the ocr workflow, and the note that Docker Desktop needs ≥ 10 GiB for the full stack (decisions).

### INF-4 Lesson 8 slow primary (lesson 8)
- Alias `demo-slow-primary`:
  - `litellm_params: { <<: *chat, model: openai/deepseek-v4.1-flash, api_base: os.environ/LITELLM_DEMO_SLOW_API_BASE }` (keeps the Go key, User-Agent and `reasoning_effort: none` from the anchors);
  - listed in `forward_client_headers_to_llm_api`, like `demo-broken-primary`;
  - `timeout: 2`, `stream_timeout: 2`, `num_retries: 0`;
  - `model_info` as `chat-small`.
  - Add `demo-slow-primary: [chat-small-backup]` to `router_settings.fallbacks`.
- Env `LITELLM_DEMO_SLOW_API_BASE` in `compose.yaml` and `.env.example`. Default `http://hang-stub:8080/v1` (INF-5). The README's TEST-NET address `http://192.0.2.1/v1` stays the documented alternative.
- Add the alias to `expected_aliases()` (`tools/derivers.py`) and the lab's `[gateway_demo].aliases`.
- Smoke: `llm.slow_fallback_demo`. The answer must come from the backup, `x-litellm-attempted-fallbacks ≥ 1`, and elapsed time ≥ 2 s.

### INF-5 Hang stub (lesson 8; decisions: "add a tiny stub service if the address refuses inside Docker")
Docker Desktop's handling of a blackhole address is not reliable across versions: a fast ICMP unreachable turns the timeout step into a second refusal step. A stub makes the hang deterministic, so it is the default, not a contingency:
- Service `hang-stub` (`python:3.13-slim` with a 15-line `infra/hang-stub/server.py`). It accepts TCP connections on 8080, reads the request and never answers.
- Not published on the host. Memory limit 32 MiB.
- Unit test: a client with a 0.5 s timeout times out instead of being refused.

### INF-6 Cooldowns and guardrails (lesson 8)
- **Cooldowns.** Add `router_settings.disable_cooldowns: true`. Otherwise, after a few failures the router would skip `demo-slow-primary` and the timeout step would measure cooldown behaviour. Lessons 1–7 use single-deployment aliases with no fallbacks and `num_retries: 0`, so the setting has no effect on them. The config comment says so, and names cooldowns as the production mitigation that lesson 8 discusses.
- **Guardrails** in `infra/litellm/guardrails/lesson8_guards.py`, both `default_on: false` and opt-in per request through the top-level `guardrails` key (lab EXT-2):
  - `l8-injection-heuristic` (`mode: pre_call`): case-folded substring and `difflib` fuzzy match (ratio ≥ 0.85) against a frozen phrase list, ported with attribution from LiteLLM's MIT heuristic keywords. It runs in `asyncio.to_thread` and raises `HTTPException(400)` on a match.
  - `l8-output-canary`: `async_post_call_streaming_iterator_hook` buffers the stream. On a canary leak it yields one replacement chunk with `"[blocked: response withheld by output guard]"`; otherwise it re-yields the original chunks.
  - Env `L8_CANARY` (generated by `scripts/gen-secrets.sh`, documented in `.env.example`).
  - `PYTHONPATH=/app/guardrails` in the `litellm` environment.
- The config comment: never enable `detect_prompt_injection` or any `default_on: true` guardrail; they would apply to lessons 1–7.
- `infra/tests/test_lesson8_guards.py`: the phrase matcher on fixed phrases; stream reassembly; replacement on a leak; identical chunks on a clean stream.
- Smoke:
  - `llm.guardrail_opt_in`: a known phrase returns 400 with the guardrail opted in, and 200 without it.
  - `llm.cache_namespace`: two identical opted-in requests with a fresh namespace give miss then hit; a third with a different namespace misses.

### INF-7 Run LiteLLM without the Langfuse callback (lesson 5, conditional)
Needed only if lesson 5's prompt-link spike shows that gateway-created generations cannot carry the prompt version. In that case, the lesson's app creates the generations itself, and the gateway must not create duplicates. Per-request callback disabling is an Enterprise feature.
- Add `infra/litellm/config.no-callbacks.yaml`, identical except `callbacks: []`. A drift test asserts the two files differ only in that key.
- Add env `LITELLM_CONFIG_FILE` (default `config.yaml`), used as `--config /app/${LITELLM_CONFIG_FILE}` with both files mounted.
- Add `make litellm-no-callbacks` and `make litellm-default`, which recreate only the `litellm` container.
- Smoke `langfuse.gateway_callback` reports which mode is active.

### INF-8 Smoke and doctor summary
New checks in `tools/derivers.py` `CHECKS`:

| Check | Needs | LLM |
|---|---|---|
| `llm.reasoning_off` | `litellm.aliases` | yes |
| `rerank.batch_128` | `rerank.via_gateway` | no |
| `rerank.long_pair` | `rerank.via_gateway` | no |
| `docling.health` | `docling` running | no |
| `llm.slow_fallback_demo` | `litellm.aliases`, `hang-stub` healthy | yes |
| `llm.guardrail_opt_in` | `litellm.aliases` | yes |
| `llm.cache_namespace` | `litellm.aliases` | yes |
| `langfuse.gateway_callback` | `langfuse.auth` | no |
| `llm.openrouter_chat` | `litellm.aliases`, `OPENROUTER_API_KEY` set | yes |

`expected_aliases()` gains `demo-slow-primary` and `chat-alt`. Every new derivers function gets a unit test in `infra/tests/test_derivers.py`.

### INF-10 OpenRouter as second provider (lesson 8; any lesson that wants `chat-alt`; decisions 2026-11-30)
- Anchor `x-openrouter`: `api_base: https://openrouter.ai/api/v1`, `api_key: os.environ/OPENROUTER_API_KEY`, `extra_headers: { HTTP-Referer: https://github.com/fsrosa/applied-ai-step-by-step, X-Title: "Applied AI, Step by Step" }`, and `extra_body: { provider: { only: [<BYOK Google provider slug>], allow_fallbacks: false } }`, so a measured call never silently switches provider. The slug (`google-ai-studio` or the BYOK one) is confirmed in the pre-flight.
- `chat-small-backup` moves to `openrouter/google/gemini-3.1-flash-lite` (replacing `glm-5.3-flash`). New alias `chat-alt` uses the same model.
- `model_info` at OpenRouter list prices (decisions: cost at list regardless of BYOK billing), from `GET https://openrouter.ai/api/v1/models` on 2026-11-30: input `2.5e-7`, cached read `2.5e-8`, output `1.5e-6` per token. `lab/config/pricing.toml` gains `[models."google/gemini-3.1-flash-lite"]` 0.25 / 0.025 / 1.50 in the same commit, and the existing lab test keeps the two files equal.
- Reasoning off for these deployments (INF-1).
- Without `OPENROUTER_API_KEY` everything else must work. `litellm.aliases` still lists the aliases. The new smoke checks `llm.openrouter_chat` and `llm.fallback_demo` report `skipped` with the reason "OPENROUTER_API_KEY not set", and `lab doctor` does the same for the backup alias. Lesson 8's fallback steps cannot run live until the key exists.
- `.env.example`: `OPENROUTER_API_KEY=` (empty, documented as optional). `infra/README.md`: alias table and the provider-pinning rule.
- Cost cross-check: confirm in the pre-flight that `x-litellm-response-cost` for the OpenRouter alias equals the list price computation, not the BYOK charge.

### INF-9 Not added (requests rejected)
- **TEI for embeddings:** `embed` (`qwen3-embedding-8b`, `dimensions: 1024`) is served by OpenCode Go through the gateway (decisions).
- **A LiteLLM database:** no lesson proves it is needed. Fallbacks, cache, guardrails and per-deployment timeouts work without it.
- **A Postgres for checkpoints:** lesson 6 uses `lab-postgres` (`PGVECTOR_URL`) with its own schema.

## 3. Files Impacted

- **Modify:**
  - `infra/compose.yaml`: `tei-rerank` flags and comment, `docling` (profile `ocr`), `hang-stub`, `litellm` env (`LITELLM_DEMO_SLOW_API_BASE`, `L8_CANARY`, `PYTHONPATH`, `LITELLM_CONFIG_FILE`) and config mounts;
  - `infra/litellm/config.yaml`: OpenRouter anchor and aliases (INF-10), `demo-slow-primary`, fallbacks, `disable_cooldowns`, guardrails block, comments;
  - `infra/infra.mk`: `ocr-up`, `ocr-down`, `litellm-no-callbacks`, `litellm-default`;
  - `infra/tools/derivers.py` and `infra/tools/probes.py`: checks, `expected_aliases`;
  - `infra/scripts/gen-secrets.sh`: `L8_CANARY`;
  - `.env.example` (`OPENROUTER_API_KEY`, `L8_CANARY`, `LITELLM_DEMO_SLOW_API_BASE`, `DOCLING_URL`);
  - `lab/config/pricing.toml` (Gemini entry, with INF-10);
  - `infra/README.md`.
- **Create:**
  - `infra/litellm/guardrails/lesson8_guards.py`;
  - `infra/litellm/config.no-callbacks.yaml` (only with INF-7);
  - `infra/hang-stub/server.py`;
  - `infra/tests/test_lesson8_guards.py`, `infra/tests/test_hang_stub.py`;
  - `infra/tests/fixtures/one-page.pdf` (CC0 text, for `docling.health`).

## 4. Testing & Verification Strategy

- **Unit:** derivers for each new check; guardrail helpers; hang stub; config drift between the two LiteLLM configs; `expected_aliases` matches `config.yaml`.
- **Integration:** `make infra-config` (compose interpolation with and without the `ocr` profile); `make infra-up && make infra-smoke` with every new check green or explicitly `skipped`; `make ocr-up`, then `docling.health`, then `make ocr-down` with every service healthy again.
- **Isolation (lesson 8 scenario 8):** after INF-4 and INF-6, a cassette-free live run of one lesson 1 sample shows no fallback, no cache hit and no guardrail.
