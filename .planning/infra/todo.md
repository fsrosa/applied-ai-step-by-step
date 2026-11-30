# Todo: Self-Hosted Infra

## Preparation
- [x] P0. Open questions resolved by `.planning/decisions.md` (spec §7); grilled in `.planning/review-wave1.md`; `state: confirmed`.
- [x] P1. Raise Docker Desktop memory to ≥ 10 GiB (currently 7.75 GiB). Confirm `docker compose version` ≥ v2.20 (`--wait` support; local is v5.1.1).
  - **Outcome:** Docker Desktop is still at 7.75 GiB (not raised). Compose v5.1.1. The full stack fits (5.5 GiB steady, about 2 GiB headroom); raising it is still recommended.
- [x] P2. Re-check pinned versions right before implementing (they move weekly): Langfuse `4.88.0`, LiteLLM `v1.111.1`, TEI `1.10.0`, pgvector `0.8.7-pg16`, ClickHouse `26.3.62.3`, Postgres `17.12`, Redis `7.4.12`, Chainguard MinIO digest `sha256:fdbc0d5b…ae4`, Alpine `3.24.4`, Caddy `2.11.9-alpine`.
  - **Outcome:** Every pinned tag exists with an arm64 manifest (2026-11-30): Langfuse 4.88.0, LiteLLM v1.111.1, TEI cpu-arm64-1.10.0 / cpu-1.10.0, pgvector 0.8.7-pg16, ClickHouse 26.3.62.3, Postgres 17.12, Redis 7.4.12, Chainguard MinIO digest, Alpine 3.24.4. Caddy is not checked (VPS phase).
- [x] P3. Diff our `compose.yaml` against the official `langfuse/langfuse` `docker-compose.yml` at tag `v4.88.0`, not `main`, and adopt any env changes.
  - **Outcome:** Diffed against `docker-compose.yml` at tag v4.88.0. Adopted: the same env set for web/worker, `mkdir /data/langfuse` in the MinIO command, `user: 101:101` on ClickHouse. Added `HOSTNAME=0.0.0.0` (upstream has no web/worker healthchecks). Omitted: ai-gateway, in-app agent, AI features, SMTP and Azure/OCI options (all empty by default upstream).

## Verification spikes (assumptions to confirm before building on them)
- [x] V1. ClickHouse 26.3 config keys for system-log TTL and memory ratio. Confirm the Chainguard MinIO runtime uid for `init-perms` chown.
  - **Outcome:** ClickHouse 26.3 accepts `max_server_memory_usage_to_ram_ratio`, `mark_cache_size`, `index_mark_cache_size`, `uncompressed_cache_size` and per-log `<ttl>` merged into the default config, **except** `opentelemetry_span_log` (it has `<engine>`: the server refused to start). Runtime uids: ClickHouse 101, Chainguard MinIO 65532.
- [x] V2. Healthcheck binaries exist in each image: `wget` in the Langfuse images, `python` in LiteLLM, `curl` or an alternative in TEI, `mc` in MinIO, `redis-cli`, `pg_isready`. Adjust the commands.
  - **Outcome:** All present: `wget` (Langfuse web and worker), `python` (LiteLLM, /app/.venv), `curl` (TEI), `mc` (MinIO), `redis-cli`, `pg_isready`/`psql`. Next binds the container hostname unless `HOSTNAME=0.0.0.0`.
- [x] V3. LiteLLM `huggingface/` rerank provider with `api_base=http://tei-rerank:80` hits TEI's `/rerank` and maps the response. If not: write a small `custom_llm` adapter, or document that the lab calls TEI directly. Also check whether `langfuse_otel` emits spans for `/rerank`.
  - **Outcome:** Works as planned: `huggingface/BAAI/bge-reranker-base` with `api_base=http://tei-rerank:80` maps TEI `[{index,score}]` to `results[{index,relevance_score}]`. Washington ranks first (0.9988). `langfuse_otel` **does** emit a GENERATION (`chat rerank`, model `rerank`) for `/rerank` and honours `traceparent`.
- [x] V4. TEI loads `cross-encoder/ms-marco-MiniLM-L-6-v2` (the low-RAM alternative), and measure the RSS of both rerankers.
  - **Outcome:** Both load. RSS: bge-reranker-base 1.93 GiB steady with `--max-batch-tokens 2048` (5.6 GiB with defaults, 4.2 GiB peak during load); MiniLM-L-6 188 MiB. Latency for the 4-doc fixture: 58 ms vs 17 ms direct. TEI's own model download is OOM-killed (Xet file buffered in RAM), so it was replaced by the `tei-model-fetch` curl one-shot.
- [x] V5. With an unreachable `api_base`, LiteLLM raises a connection error that triggers `fallbacks`. Record the exact response header names for attempted fallbacks / served model group / cache hit, then save real header captures as test fixtures.
  - **Outcome:** Verified with a throwaway LiteLLM 1.111.1 using `mock_response` deployments (no key, no cost). A connection-refused primary triggers the fallback: `x-litellm-attempted-fallbacks: 1`, `x-litellm-model-group: chat-small-backup`, body `model` = `muse-wonder-1.0`. A cache hit carries `x-litellm-cache-key`; a miss and a no-opt-in request do not. A wrong master key returns 400 `No connected db.`, and a bad upstream key returns 401 `OpenAIException - Invalid credential`. Captures in `infra/tests/fixtures/litellm_headers.json`.
- [x] V6. Langfuse v4 public API: endpoint to read observations by trace id (`/api/public/v2/observations?traceId=`), endpoint to ingest one test span without the SDK (OTLP JSON vs `/api/public/ingestion`), and that an inbound W3C trace id becomes the Langfuse trace id. Check against the server's OpenAPI spec.
  - **Outcome:** v4 runs in `events_only` mode: `/api/public/traces/{id}` and `/api/public/observations` are disabled. Write path: `POST /api/public/otel/v1/traces` (OTLP JSON accepted; `x-langfuse-ingestion-version: 4` recommended, and LiteLLM sends it). Read path: `GET /api/public/v2/observations?traceId=`. The inbound W3C trace id **is** the Langfuse trace id. Send-to-readable takes 2–6 s.
- [x] V7. LiteLLM config: YAML anchors/`x-` top-level keys accepted, or inline them. `os.environ/` resolution in `api_base`. The proxy starts with an empty `OPENCODE_API_KEY`.
  - **Outcome:** The `x-opencode` top-level key and the `<<: *opencode` merges in flow mappings are accepted. `os.environ/` resolves in `api_base`/`api_key`. The proxy starts with an empty `OPENCODE_API_KEY` and lists all 9 aliases (chat calls then return 500 AuthenticationError).
- [x] V8. OpenCode via `openai/` provider: streamed chat completions with `stream_options.include_usage`, `response_format: json_schema` (strict), streamed `tools`, `seed` and zero reasoning tokens for the four chat aliases; `embed` returns 1024-dim vectors. Needs the key; cost < $0.01. (Re-scoped by the OpenCode Go migration: base `https://opencode.ai/inference/go/openai/v1`, `chat-small-backup = glm-5.3-flash`, `embed = qwen3-embedding-8b`.)
  - **Outcome (2026-11-30, through the gateway, one `x-opencode-session` per run, max_tokens ≤ 60):**

    | Alias (upstream) | Stream + usage | json_schema strict | Streamed tool call | seed | Reasoning tokens | LiteLLM cost = Go `list_cost` | Go `allowance / list_cost` |
    |---|---|---|---|---|---|---|---|
    | `chat-small` (deepseek-v4.1-flash) | pass, final chunk has usage | schema-valid | `get_weather({"city":"Lisbon"})`, `finish_reason=tool_calls` | accepted | 0 | yes (2.7e-6) | 0.6 |
    | `chat-small-backup` (glm-5.3-flash) | pass | schema-valid | pass | accepted | 0 | yes (4.35e-6) | 1.0 |
    | `chat-large` (kimi-k3.1-pro) | pass | schema-valid | pass | accepted | 0 | yes (1.34e-4) | 1.0 |
    | `judge` (gpt-6-luna) | pass | schema-valid | pass | accepted | 0 | yes (3.7e-6) | 4.0 |
    | `embed` (qwen3-embedding-8b) | n/a | n/a | n/a | n/a | n/a | smoke: 2 x 1024 dims, cosine 0.638 | n/a |

    - **Strict schema:** the prompt explicitly asked for `{"answer":"maybe","why":"unsure"}` against an `enum ["yes","no"]`, `additionalProperties: false` schema. All four returned schema-valid JSON. This is strong evidence of enforcement, not proof of constrained decoding: the lab must still validate and count parse failures (lesson 1 does).
    - **`x-opencode-session` is mandatory:** without it Go answers 400 `MissingSessionID` before checking the key. Forwarded via `litellm_settings.model_group_settings.forward_client_headers_to_llm_api` (all OpenCode aliases), verified upstream with an echo server: the client's `x-opencode-session` arrives; `x-stainless-*` and `traceparent` do not. Classifier and fixture updated (`missing_session_error_body`).
    - **User-Agent:** `extra_headers: {User-Agent: applied-ai-lab/0.1}` in `litellm_params` replaces the OpenAI SDK UA upstream (echo-verified).
    - **Reasoning:** `reasoning_effort: none` in `litellm_params` is a default that a client `reasoning_effort` overrides (echo-verified); with it, reasoning tokens are 0 on all four models.
    - **Embeddings `dimensions`:** LiteLLM 1.111.1 rejects `dimensions` for a non `text-embedding-3` openai model (`UnsupportedParamsError`). `dimensions: 1024` + `allowed_openai_params: [dimensions]` on the deployment sends 1024 upstream whether or not the client sends it (echo-verified, live 1024).
    - **Streaming:** usage arrives in the final chunk (with LiteLLM's `cost`) but without `usage.opencode`. Only non-streamed responses carry `usage.opencode.{billing_source, list_cost, allowance, tokens}`.
    - **Go usage windows:** 0% rolling / weekly / monthly before and after (the endpoint reports whole percents). Spend by `list_cost`: about $0.001 for V8 + smoke + fixture captures.
    - Smoke with the key: `make infra-smoke` 22/22 pass (chat, 1024-dim embed, trace in Langfuse with cost, cache opt-in, real fallback to `glm-5.3-flash`).

- [x] V10. OpenRouter as second provider (decisions.md "OpenRouter as second provider"): `chat-small-backup` and `chat-alt` = `openrouter/google/gemini-3.1-flash-lite`, pinned to Google AI Studio (BYOK), reasoning off, attribution headers, list prices; the gateway and smoke survive an empty `OPENROUTER_API_KEY`.
  - **Outcome (2026-11-30):**

    | Alias (upstream) | Provider served | Stream + usage | json_schema strict | Tool call (streamed / non-streamed) | seed | Reasoning tokens | Cost header |
    |---|---|---|---|---|---|---|---|
    | `chat-alt` (gemini-3.1-flash-lite) | Google AI Studio, `is_byok: true` | pass | schema-valid against a conflicting prompt | pass / pass | accepted | 0 (client `low`: 122) | list price (4.75e-6), OpenRouter `usage.cost` 0 |
    | `chat-small-backup` (same) | Google AI Studio | covered by `chat-alt` (same deployment params) | | | | | |
    | `demo-broken-primary` -> `chat-small-backup` | Google AI Studio | streamed fallback ok | | | | | `x-litellm-attempted-fallbacks: 1` |

    - **Parameters:** `extra_body: {provider: {only: [google-ai-studio], allow_fallbacks: false}}` in `litellm_params` reaches the upstream body (a top-level `provider:` key works too; echo-verified). `reasoning_effort: none` is sent as OpenRouter's top-level `reasoning_effort`, and it is honoured (0 vs 122 reasoning tokens with a client `low`). `extra_headers` replaces LiteLLM's default `HTTP-Referer: https://litellm.ai` / `X-Title: liteLLM`. `x-opencode-session` is not forwarded to OpenRouter (not in `forward_client_headers_to_llm_api`).
    - **Cost:** LiteLLM's openrouter provider copies OpenRouter's `usage.cost` into hidden params, yet `x-litellm-response-cost` came out at our `model_info` list price, equal to `usage.cost_details.upstream_inference_cost`.
    - **Served model:** streamed chunks echo the alias (`chat-small-backup`) as `model`, also after a fallback. Only `x-litellm-model-name` names the upstream. The lab must read the header (lab-extensions EXT-3).
    - **Empty key:** LiteLLM starts healthy; OpenRouter aliases answer 401 `OpenrouterException ... No cookie auth credentials found` (classified as "OpenRouter rejected OPENROUTER_API_KEY"). The smoke skips `alt.*` and `llm.fallback_demo` (exit 0); `lab doctor` reports `openrouter key: skip` and `--probe` skips `chat-alt`.
    - **503 "high demand":** none observed in about 12 calls. Smoke OpenRouter checks retry 429/5xx up to 3 times; the lab already treats HTTP 503 and in-stream `error` events as `TransportError` (regression tests added). Latency under load: single calls of 25–30 s.
    - **Smoke with both keys:** 25/25 pass. **Spend:** OpenRouter credits $0; BYOK usage +$0.00029 (billed by Google, list-equivalent), mostly the deliberate reasoning-on check; Go 0% on every window.

## Implementation Steps (Inside-Out)
- [x] 1. **Layer 1 derivers + unit tests** (`infra/tools/derivers.py`, `infra/tests/test_derivers.py`): `parse_dotenv`, `validate_env` (local + vps), `plan_checks`, `classify_http_failure`, `make_traceparent`, `rerank_order_ok`, `cache_hit_observed`, `fallback_observed`, `summarize`, `expected_aliases`. Tests as listed in spec §4.1. `make infra-test` green.
- [x] 2. **Layer 2 runner + tests** (`infra/tools/runner.py`, `infra/tests/test_runner.py`): ordered execution, dependency skip, `poll` with an injected clock, exception → `fail`.
- [x] 3. **Layer 3 adapters** (`infra/tools/probes.py`): HTTP via `urllib`, `docker compose ps --format json`, `compose exec`, port probe.
- [x] 4. **Layer 3 declarative infra**:
  - [x] 4a. `infra/compose.yaml`: Langfuse stack (web, worker, Postgres, ClickHouse, Redis, MinIO) with healthchecks, limits, bind mounts, namespaced env mapping, `LANGFUSE_INIT_*` from `.env`, no `langfuse-ai-gateway`.
  - [x] 4b. `init-perms` one-shot + `infra/clickhouse/config.d/langfuse-small.xml`.
  - [x] 4c. `lab-postgres` + `infra/postgres-lab/init/001-extensions.sql`.
  - [x] 4d. `litellm-cache`, `tei-rerank` (arch-based `TEI_TAG`), `litellm` + `infra/litellm/config.yaml` (alias table exactly as `.planning/decisions.md`, prices dated 2026-11-30, `langfuse_otel`, `default_off` cache, lesson-8-only fallbacks, `num_retries: 0`, `drop_params: false`, `background_health_checks: false`).
  - [x] 4e. `make infra-config` passes (compose interpolation is valid with `.env.example` copied to `.env`).
- [x] 5. **Layer 4 entrypoints**:
  - [x] 5a. `infra/smoke.py` CLI (`--preflight`, `--health-only`, `--json`, `--env-file`), with fixtures in `infra/tools/fixtures.py`.
  - [x] 5b. `infra/infra.mk`, included by the root `Makefile` (deviation, spec §9; keep the `contract-*` targets, `.PHONY` and `## help` conventions): `infra-preflight`, `infra-up`, `infra-down`, `infra-reset` (confirm; keeps `tei-models/` unless `RESET_MODELS=1`), `infra-status`, `infra-health`, `infra-logs`, `infra-smoke`, `infra-test`, `infra-config`, `infra-pull`.
  - [x] 5c. `infra/scripts/gen-secrets.sh` (prints only).
  - [x] 5d. `.env.example` rewritten with every variable from spec §3.3 (infra and lab sections), grouped and commented. Keep `OPENCODE_BASE_URL=https://opencode.ai/zen/v1`.
  - [x] 5f. `.github/workflows/infra.yml`: on changes to `infra/**`, `.env.example` or the workflow, run `make infra-test` and `cp .env.example .env && make infra-config` (no Docker daemon needed for `config`). Path filters must not overlap with `contract.yml` in a way that changes its behaviour (they are independent jobs).
  - [x] 5e. `infra/README.md` runbook (prerequisites, URLs, credentials, aliases, lesson-8 knobs, reset semantics, troubleshooting, measured RAM + cold-start time).

## Verification & Polish
- [x] Scenario 1: clean `infra/data`, no key → `make infra-up && make infra-smoke` exits 0 with the SKIP banner. Record the cold-start time.
- [x] Scenario 5: broken `.env` → exit 2, all issues listed, no containers started. Port-conflict case too.
- [x] Scenario 6: rerank fixture ranks Washington first, via the gateway and directly on :8080. Record latency.
- [x] Scenario 3: down/up keeps traces, lab rows and the single org/project.
- [x] Scenario 4: reset prompt refuses without confirmation. After reset, smoke passes with the same `.env` and the model is not re-downloaded.
- [x] Scenario 10: `infra-status` makes no paid calls; `infra-logs SERVICE=…` works.
- [x] Scenario 11: `docker stats --no-stream` total ≤ 5.5 GB; numbers go in the README.
- [x] Scenario 12: change the Langfuse keys in `.env` → auth check fails with both remedies; dependents are skipped.
- [x] Scenario 14: from the host, create a `vector(1024)` table + HNSW index via `PGVECTOR_URL`; Langfuse Postgres is not reachable from the host.
- [ ] *When the key arrives:* Scenarios 2, 7, 8, 9, 13 and spike V8.
- [x] `make infra-test` green; `make infra-config` green; no secrets in tracked files (`git grep -n "sk-lf-\|pk-lf-"` hits only `.env.example` local defaults).
- [ ] Run `/review-wap`.
- [x] Promote `architecture.md` to `docs/architecture/infra/self-hosted-stack.md`.

## Phase 2: VPS (after VPS access; not blocking)
- [ ] 6. `infra/compose.vps.yaml` overlay: Caddy `2.11.9-alpine` on 80/443 only, no other host ports, `LANGFUSE_AUTH_DISABLE_SIGNUP=true`, `LANGFUSE_PUBLIC_URL=https://langfuse.<domain>`.
- [ ] 7. `infra/caddy/Caddyfile`: TLS via ACME (`ACME_EMAIL`), `langfuse.<domain>` → `langfuse-web:3000`. No media host (no media uploads, decided).
- [ ] 8. Private access: Tailscale (or documented SSH tunnel) for LiteLLM :4000 and lab DB :5433; ufw 22/80/443.
- [ ] 9. Regenerate all secrets (`gen-secrets.sh`); `INFRA_ENV=vps` preflight passes.
- [ ] 10. `infra/scripts/backup.sh` / `restore.sh`: `pg_dump` ×2, ClickHouse `BACKUP`, MinIO mirror → restic (`BACKUP_REMOTE`), 7 daily + 4 weekly, systemd timer or cron.
- [ ] 11. Scenario 15: a public trace opens logged-out over HTTPS; external port scan shows only 22/80/443; restore drill on a scratch VM brings the trace back.
- [ ] 12. Lab contract hook (lab plan, not infra): mark step traces public and write `trace_url` only when `LANGFUSE_PUBLIC_URL` is `https://`.
