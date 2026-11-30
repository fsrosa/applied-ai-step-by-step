---
state: confirmed
complexity: complex
ticket: N/A
branch: main
---

# Specification: Self-Hosted Infra (Langfuse, pgvector, LiteLLM, CPU reranker)

## 1. Summary & Goals

`infra/` runs every service the **lab** needs, 100% self-hosted with Docker Compose. It runs on the developer laptop now and moves to a GPU-less VPS later. The **site** needs no infra: it is a static Vercel build that replays `lessons/*.json` (see `.planning/lesson-contract/spec.md`).

What gets delivered:

1. **Langfuse** (web, worker, Postgres, ClickHouse, Redis, MinIO). Headless init: a fresh `make infra-up` creates the org, project, admin user and API keys that match `.env`, with no UI clicks.
2. **Lab Postgres 16 + pgvector** on host port `5433`, separate from Langfuse's Postgres. An init SQL script enables `vector`.
3. **LiteLLM proxy** on `:4000`, the only LLM gateway (OpenAI-compatible). Upstream is OpenCode Zen/Console. It defines stable aliases for the lab, sends traces to Langfuse over OTel, has an opt-in Redis cache and fallback chains built for lesson 8.
4. **CPU reranker**: Hugging Face Text Embeddings Inference (TEI, CPU build) serving a cross-encoder, reached through LiteLLM's `/rerank`.
5. **Makefile targets** (`infra-up/down/reset/status/health/logs/smoke/test`), a healthcheck on every service, bind-mounted data under `infra/data/` (already gitignored), and memory limits sized for a small VPS.
6. **Smoke test** (`infra/smoke.py`, stdlib Python). It checks every service and makes one chat call and one embedding call through LiteLLM. Then it confirms the trace landed in Langfuse. Without `OPENCODE_API_KEY` it still runs: LLM checks are `SKIP` with a clear message, and every non-LLM check (including rerank and a Langfuse ingest round-trip) runs normally.
7. **VPS phase (later, non-blocking)**: Caddy with TLS, public Langfuse for `trace_url` links, private access to LiteLLM/Postgres, and backups.

Non-goals: lab code, DB schemas for lessons (lab-owned migrations), guardrail rules (lesson 8 plan), Kubernetes, HA, any local LLM.

### 1.1 Research findings that shape this plan (verified 2026-11-30)

| Topic | Finding | Consequence |
|---|---|---|
| Langfuse version | The official `docker-compose.yml` on `main` is **Langfuse v4** (`LANGFUSE_IMAGE_TAG` default `4`; latest release `v4.88.0`, 2026-11-26). v3 is the previous major. The Python SDK v5 (latest `5.2.0` on PyPI) requires server ≥ 4.59. v4 requires ClickHouse ≥ 25.12. | Pin **v4.88.0** (decided in `.planning/decisions.md`). Same component set as v3: web, worker, Postgres, ClickHouse, Redis, MinIO. The lab uses SDK v5. |
| Langfuse AI Gateway | The v4 compose adds an optional `langfuse-ai-gateway` (beta, port 3031). | **Omitted.** LiteLLM is the gateway (charter). This saves RAM and avoids two gateways. |
| Headless init | `LANGFUSE_INIT_ORG_ID`, `_ORG_NAME`, `_PROJECT_ID`, `_PROJECT_NAME`, `_PROJECT_PUBLIC_KEY`, `_PROJECT_SECRET_KEY`, `_PROJECT_RETENTION`, `_USER_EMAIL`, `_USER_NAME`, `_USER_PASSWORD`. Resources are created only *if they do not exist*. Values must not be double-quoted in Compose. | Lab keys in `.env` feed `LANGFUSE_INIT_PROJECT_*` directly, so there is a single source. Changing keys later has no effect without a reset (handled in Scenario 12). |
| Langfuse SDK env | Python SDK v5 reads `LANGFUSE_BASE_URL`. LiteLLM's `langfuse_otel` reads `LANGFUSE_HOST` / `LANGFUSE_OTEL_HOST`. | `.env` keeps `LANGFUSE_HOST` and adds `LANGFUSE_BASE_URL`, both set to the same value. |
| Public traces | `set_current_trace_as_public()` (SDK v5) or the UI "Make Public" action creates a link that works without login. Only *disabling* sharing instance-wide is Enterprise. | A public `trace_url` requires a public HTTPS Langfuse (VPS phase). Locally, `trace_url` stays `null` (contract rule L20 requires `https://`). |
| OpenCode Zen | Rebranded "OpenCode Console". The documented chat-completions base is `https://opencode.ai/inference/openai/v1`. `https://opencode.ai/zen/v1` still answers (`/models` returns 200 with 110 models, including every id in the alias table below). Auth: `Authorization: Bearer $OPENCODE_API_KEY`. The docs list `deepseek-v4.1-flash` and `kimi-k3.1-pro` on chat completions but `gpt-6-luna` and `muse-wonder-1.0` on the **Responses** API; "every text model also works through the other APIs, which Console translates." Free-tier models do **not** work from third-party clients. | LiteLLM uses the `openai/<model-id>` provider against `OPENCODE_BASE_URL` = `https://opencode.ai/zen/v1` (decided in `.planning/decisions.md`; switch to `/inference/openai/v1` only if calls fail). `gpt-6-luna` (judge, chat-large-backup) and `muse-wonder-1.0` (chat-small-backup) go through the chat-completions translation, so streaming usage, tools and `json_schema` on them must be proven (spike V8). Free models are unusable. |
| OpenCode embeddings | **Available**: `bge-m3` ($0.01/M, 1024 dims, open weights), `text-embedding-3-small` ($0.02/M), `qwen3-embedding-8b`, `voyage-4`, `cohere-embed-v5-*`, and others, on the OpenAI Embeddings API. Not on the free tier. | `embed` alias → OpenCode `bge-m3` (decided), so no embedding container is needed. Vector columns are `vector(1024)`. |
| OpenCode rerank | **Not available.** The model list types are chat / embedding / decision / image / video / realtime / transcription, with no rerank. | A CPU reranker is needed: TEI. |
| LiteLLM | Latest stable `v1.111.1` (2026-11-29), multi-arch (`ghcr.io/berriai/litellm:v1.111.1`). For Langfuse v3/v4 the recommended callback is `langfuse_otel` with `LITELLM_OTEL_V2=true`, `LITELLM_OTEL_LANGFUSE_SPAN_SCOPE=llm_only`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=span_only`. An inbound W3C `traceparent` is honoured, so gateway spans nest in the caller's trace. | The lab's Langfuse traces and the gateway's generations share one trace. The smoke test uses `traceparent` for deterministic lookup. |
| LiteLLM fallback testing | Since proxy v1.85, `mock_testing_fallbacks` request flags are **stripped** and have no effect. The docs say: trigger a real provider error. | Fallback demo = an alias whose upstream is deliberately unreachable (configurable). See §2.3. |
| LiteLLM cache | `cache_params.mode: default_off` makes caching opt-in per request with `"cache": {"use-cache": true}`. The cache key is a hash of the full request. The `x-litellm-cache-key` header appears on hits. `/cache/ping` endpoint. | The cache cannot silently distort latency/cost metrics in lessons 1–7. Lesson 8 opts in. |
| LiteLLM rerank | The `huggingface/<model>` rerank provider accepts a custom `api_base` (TEI-style endpoint). | `rerank` alias → TEI container (to verify in todo V3). |
| TEI | `v1.10.0` (2026-11-25). `cpu-1.10.0` is **amd64-only**, and `cpu-arm64-1.10.0` exists. | The Makefile picks the tag by `uname -m` (this laptop is arm64). |
| Sizing | The official Langfuse compose guidance is 4 cores / 16 GiB for a single VM; that is production-ish. Per-service production minimums are higher still. | Our load is tiny (offline lesson runs). We budget ~5 GB steady and recommend an 8 GB VPS minimum (§5). |
| Local Docker | Docker Engine 29.4 arm64, Compose v5.1.1, **Docker VM memory 7.75 GiB**, 18 CPUs. | Recommend raising Docker Desktop memory to ≥ 10 GiB (todo P1). |

## 2. Layered Architecture Plan (Inside-Out)

Most of `infra/` is declarative config (Compose, LiteLLM YAML, SQL). The *logic* lives in a small, stdlib-only Python toolkit used by the Makefile preflight and the smoke test. That toolkit follows the layers.

### Layer 1: Derivers (pure, no I/O) — `infra/tools/derivers.py`

| Function | Input → Output | Rules |
|---|---|---|
| `parse_dotenv(text: str) -> dict[str, str]` | `.env` file text → mapping | `KEY=VALUE`; ignores blanks and `#` comments; strips surrounding single/double quotes; no variable expansion; last duplicate wins. |
| `validate_env(env: Mapping[str,str], mode: Literal["local","vps"]) -> list[Issue]` | env → issues (`level: error\|warning`, `var`, `message`, `fix`) | **Errors**: required vars missing or empty (list in §3.3, "required" column); `LANGFUSE_PUBLIC_KEY` not prefixed `pk-lf-`; `LANGFUSE_SECRET_KEY` not prefixed `sk-lf-`; `LITELLM_MASTER_KEY` not prefixed `sk-`; `LANGFUSE_ENCRYPTION_KEY` not exactly 64 hex chars; `PGVECTOR_URL` user/password/port/db inconsistent with `LAB_POSTGRES_*` and port `5433`; `LANGFUSE_BASE_URL != LANGFUSE_HOST`. Lab-only variables (`LAB_*`) are validated by the lab, not here. **Warnings**: `OPENCODE_API_KEY` empty ("LLM checks will be skipped"). **VPS mode only, errors**: any secret still equal to its `.env.example` local default; `LANGFUSE_PUBLIC_URL` not `https://`; `INFRA_DOMAIN` / `ACME_EMAIL` empty. |
| `plan_checks(env, flags) -> list[CheckSpec]` | env + CLI flags (`health_only`) → ordered check plan | Every `CheckSpec` has `id`, `needs` (prior check ids), `requires_llm: bool`. If `OPENCODE_API_KEY` is empty, each `requires_llm` check becomes `skip` with reason `OPENCODE_API_KEY not set`. `health_only` keeps only container-health and endpoint-health checks. |
| `classify_http_failure(service, status, body) -> Diagnosis` | HTTP status/body → human message + fix | Langfuse 401 → "Langfuse rejected the keys in .env. Langfuse only creates keys on first start; run `make infra-reset` or paste the UI keys into .env." LiteLLM upstream 401 → "OpenCode rejected OPENCODE_API_KEY." LiteLLM 400 with `model` → "Alias not in infra/litellm/config.yaml." Connection refused → "service not running; see `make infra-logs SERVICE=…`." Others → status + first 200 chars of body. |
| `make_traceparent(random16: bytes, random8: bytes) -> tuple[str, str]` | random bytes → (`traceparent` header, 32-hex trace id) | W3C format `00-<32hex>-<16hex>-01`; rejects all-zero ids. |
| `rerank_order_ok(results, expected_top_index) -> bool` | rerank response → verdict | Top result index equals the known relevant document of the fixture (§4.3). |
| `cache_hit_observed(first_headers, second_headers) -> bool` | two response header maps → verdict | The second response has an `x-litellm-cache-key` header and the first was not a cache hit. |
| `fallback_observed(headers, expected_served_alias) -> bool` | response headers → verdict | `x-litellm-attempted-fallbacks` ≥ 1, and the served model group matches the backup (header name to verify, todo V5). |
| `summarize(results) -> Summary` | check results → report lines + exit code | `0` if no `fail` (skips allowed); `1` if any `fail`; `2` if preflight had errors (no checks ran). Every `skip` is listed with its reason in a final banner. |
| `expected_aliases() -> frozenset[str]` | constant | `{chat-small, chat-small-backup, chat-large, chat-large-backup, judge, embed, rerank, chat-resilient, demo-broken-primary}`. The smoke test compares it against LiteLLM `/v1/models`. |

### Layer 2: Orchestration — `infra/tools/runner.py`

- `run(plan, probes, clock) -> list[CheckResult]` executes checks in plan order. It skips a check whose `needs` failed (`skip: dependency <id> failed`). It times each check.
- `poll(fn, timeout_s, interval_s, clock)` is used for the asynchronous checks: Langfuse trace visibility (≤ 90 s, because ingestion goes through Redis → worker → ClickHouse) and container health (≤ 300 s on the first TEI model download).
- The probe dependency is injected (a `Probes` protocol), so the runner can be tested with fakes.

### Layer 3: Side effects & adapters

**Toolkit adapters** — `infra/tools/probes.py` (stdlib `urllib`, `subprocess`, `socket`):
- `http(method, url, headers, json_body, timeout) -> (status, headers, body)`.
- `compose_ps() -> list[ServiceState]` via `docker compose ... ps --format json`.
- `compose_exec(service, argv) -> (rc, stdout)`: used for `psql` and `mc` checks, so no Python DB driver is needed.
- `port_in_use(port) -> bool` for preflight.

**Declarative infra** — `infra/compose.yaml` (project name `applied-ai`), 10 long-running services plus 1 one-shot:

| Service | Image (pinned) | Host port | Purpose | Healthcheck |
|---|---|---|---|---|
| `init-perms` (one-shot) | `alpine:3.24.4` | — | `mkdir -p` + `chown` the bind-mount dirs (ClickHouse `101:101`, MinIO nonroot uid; confirm the uid in V1). Others `depends_on: service_completed_successfully`. | n/a |
| `langfuse-web` | `langfuse/langfuse:4.88.0` | `3000` | UI + public API + OTLP ingest + headless init | `wget -qO- http://127.0.0.1:3000/api/public/health` |
| `langfuse-worker` | `langfuse/langfuse-worker:4.88.0` | `127.0.0.1:3030` | async ingestion → ClickHouse | `wget -qO- http://127.0.0.1:3030/api/health` |
| `langfuse-postgres` | `postgres:17.12` | none (internal) | Langfuse metadata (users, projects, keys, prompts) | `pg_isready -U postgres` |
| `langfuse-clickhouse` | `clickhouse/clickhouse-server:26.3.62.3` | none | traces/observations/scores | `wget --spider http://localhost:8123/ping` |
| `langfuse-redis` | `redis:7.4.12` | none | Langfuse queue + cache, `noeviction`, password | `redis-cli -a $PW ping` |
| `langfuse-minio` | `cgr.dev/chainguard/minio@sha256:fdbc0d5b977a24ad86a8525f49c6bec64fe869742f92b9009957e67f80729ae4` (`latest` as of 2026-11-30; Chainguard's free tier only ships `latest`, so pin by digest) | `127.0.0.1:9090` (S3 API, for browser media uploads) | event + media blobs, bucket `langfuse` | `mc ready local` |
| `lab-postgres` | `pgvector/pgvector:0.8.7-pg16` | `5433` | lab data | `pg_isready -U $LAB_POSTGRES_USER -d $LAB_POSTGRES_DB` |
| `litellm` | `ghcr.io/berriai/litellm:v1.111.1` | `4000` | gateway | `python -c "urllib.request.urlopen('http://127.0.0.1:4000/health/liveliness')"` (use python because the image may lack curl; V2) |
| `litellm-cache` | `redis:7.4.12` | none | LiteLLM response cache, `maxmemory 64mb`, `allkeys-lru`, no persistence | `redis-cli -a $PW ping` |
| `tei-rerank` | `ghcr.io/huggingface/text-embeddings-inference:${TEI_TAG}` (`cpu-1.10.0` on amd64, `cpu-arm64-1.10.0` on arm64) | `127.0.0.1:8080` (direct debug / fallback path) | cross-encoder rerank `BAAI/bge-reranker-base` | `GET /health` (binary to verify, V2); `start_period: 300s` for the first model download |

Not included: `langfuse-ai-gateway` (§1.1); Caddy (VPS overlay, §6).

Compose rules:
- Port bindings: every published host port (`3000`, `3030`, `4000`, `5433`, `8080`, `9090`) binds `127.0.0.1`, so nothing is reachable from the LAN. Langfuse Postgres/ClickHouse/Redis and the LiteLLM cache publish nothing. The VPS overlay removes all host ports and adds Caddy on 80/443.
- **Separate Redis for LiteLLM cache.** Langfuse Redis must be `noeviction` (BullMQ queues). A response cache needs LRU eviction. Sharing them risks either filling Langfuse's queue memory or evicting queue jobs.
- **Env namespacing.** The root `.env` is shared with the lab, so generic upstream names (`DATABASE_URL`, `SALT`, `ENCRYPTION_KEY`, `NEXTAUTH_SECRET`, `REDIS_AUTH`, `CLICKHOUSE_PASSWORD`, `MINIO_ROOT_PASSWORD`) are **not** used in `.env`. `.env` uses `LANGFUSE_*`-prefixed names, and `compose.yaml` maps them to the container's expected names. Langfuse `DATABASE_URL` is assembled in compose from `LANGFUSE_DB_PASSWORD`.
- `LANGFUSE_INIT_PROJECT_PUBLIC_KEY: ${LANGFUSE_PUBLIC_KEY}` and `..._SECRET_KEY: ${LANGFUSE_SECRET_KEY}` give a single source of truth.
- Langfuse env set in compose (not `.env`): `TELEMETRY_ENABLED=false`, `LANGFUSE_ENABLE_EXPERIMENTAL_FEATURES=false`, `AUTH_DISABLE_SIGNUP=${LANGFUSE_AUTH_DISABLE_SIGNUP}`, `NODE_OPTIONS=--max-old-space-size=1024`, `TZ=UTC` on Postgres/ClickHouse, `CLICKHOUSE_CLUSTER_ENABLED=false`, S3 endpoints `http://langfuse-minio:9000` internally, `LANGFUSE_S3_MEDIA_UPLOAD_ENDPOINT=${LANGFUSE_MINIO_PUBLIC_URL}` on web.
- LiteLLM container env (compose-fixed): `LANGFUSE_HOST=http://langfuse-web:3000` (internal, overriding the laptop URL), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LITELLM_OTEL_V2=true`, `LITELLM_OTEL_LANGFUSE_SPAN_SCOPE=llm_only`, `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=span_only`, `OPENCODE_API_KEY=${OPENCODE_API_KEY:-}` (empty allowed), `OPENCODE_BASE_URL`, `LITELLM_MASTER_KEY`, `LITELLM_CACHE_REDIS_PASSWORD`, `LITELLM_DEMO_PRIMARY_API_BASE`. Command: `--config /app/config.yaml --port 4000 --num_workers 1`.
- LiteLLM `depends_on`: `litellm-cache` healthy and `tei-rerank` started, **not** `langfuse-web`. The gateway must serve even if tracing is down; the callback fails soft.
- Memory limits (`deploy.resources.limits.memory`) per §5.
- `restart: unless-stopped` everywhere.
- Volumes (bind mounts): `infra/data/{langfuse-postgres,langfuse-clickhouse,langfuse-clickhouse-logs,langfuse-redis,langfuse-minio,lab-postgres,tei-models}`. `litellm-cache` has no volume (ephemeral by design).

**`infra/litellm/config.yaml`** (model ids live here: committed, reviewable, and recorded in lesson provenance; not in `.env`):

```yaml
# Prices: https://opencode.ai/docs/zen "Pricing" + "Embedding pricing", captured 2026-11-30 (USD per token).
# Alias -> model id table is binding: .planning/decisions.md. Keep it identical to lab/config/models.toml.
x-opencode: &opencode
  api_base: os.environ/OPENCODE_BASE_URL
  api_key: os.environ/OPENCODE_API_KEY

model_list:
  - model_name: chat-small               # default generator. Price is a temporary 60% discount (list: 3.0e-7 / 1.2e-6)
    litellm_params: { <<: *opencode, model: openai/deepseek-v4.1-flash }
    model_info: { input_cost_per_token: 1.2e-7, output_cost_per_token: 4.8e-7, cache_read_input_token_cost: 2.4e-9 }
  - model_name: chat-small-backup        # lesson-8 fallback target, second model for comparisons. 33x chat-small input price
    litellm_params: { <<: *opencode, model: openai/muse-wonder-1.0 }
    model_info: { input_cost_per_token: 4.0e-6, output_cost_per_token: 2.0e-5, cache_read_input_token_cost: 2.0e-7 }
  - model_name: chat-large               # only agents, supervisor, capstone
    litellm_params: { <<: *opencode, model: openai/kimi-k3.1-pro }
    model_info: { input_cost_per_token: 2.0e-6, output_cost_per_token: 1.0e-5, cache_read_input_token_cost: 2.0e-7 }
  - model_name: chat-large-backup        # manual remap target for chat-large (no automatic router fallback, see below)
    litellm_params: { <<: *opencode, model: openai/gpt-6-luna }
    model_info: { input_cost_per_token: 1.0e-7, output_cost_per_token: 5.0e-7, cache_read_input_token_cost: 1.0e-8 }
  - model_name: judge                    # different family from the generators (self-preference bias)
    litellm_params: { <<: *opencode, model: openai/gpt-6-luna }
    model_info: { input_cost_per_token: 1.0e-7, output_cost_per_token: 5.0e-7, cache_read_input_token_cost: 1.0e-8 }
  - model_name: embed                    # bge-m3, 1024 dims (pgvector HNSW limit is 2000)
    litellm_params: { <<: *opencode, model: openai/bge-m3 }
    model_info: { mode: embedding, input_cost_per_token: 1.0e-8 }
  - model_name: rerank
    litellm_params:
      model: huggingface/BAAI/bge-reranker-base
      api_base: http://tei-rerank:80
      api_key: "none"
    model_info: { mode: rerank, input_cost_per_token: 0 }
  # Lesson 8 only. Same model as chat-small, with a fallback chain.
  - model_name: chat-resilient
    litellm_params: { <<: *opencode, model: openai/deepseek-v4.1-flash }
    model_info: { input_cost_per_token: 1.2e-7, output_cost_per_token: 4.8e-7, cache_read_input_token_cost: 2.4e-9 }
  # Lesson 8 only. Same model as chat-small; upstream deliberately unreachable unless LITELLM_DEMO_PRIMARY_API_BASE is repaired.
  - model_name: demo-broken-primary
    litellm_params:
      model: openai/deepseek-v4.1-flash
      api_base: os.environ/LITELLM_DEMO_PRIMARY_API_BASE
      api_key: os.environ/OPENCODE_API_KEY
      timeout: 5
      num_retries: 0
    model_info: { input_cost_per_token: 1.2e-7, output_cost_per_token: 4.8e-7, cache_read_input_token_cost: 2.4e-9 }

litellm_settings:
  callbacks: ["langfuse_otel"]
  drop_params: false          # never silently drop response_format/tools: lesson 1 measures parse failures
  cache: true
  cache_params:
    type: redis
    host: litellm-cache
    port: 6379
    password: os.environ/LITELLM_CACHE_REDIS_PASSWORD
    namespace: litellm
    mode: default_off         # opt-in per request: {"cache": {"use-cache": true}}
    ttl: 86400

router_settings:
  num_retries: 0              # the lab owns transport retries and excludes their time from latency (lab spec §5.5);
                              # gateway-side retries would be invisible to it and inflate measured latency
  timeout: 60                 # equals lab.toml timeout_s
  fallbacks:                  # ONLY on lesson-8 aliases; lesson aliases fail honestly
    - chat-resilient: [chat-small-backup]
    - demo-broken-primary: [chat-small-backup]

general_settings:
  master_key: os.environ/LITELLM_MASTER_KEY
  background_health_checks: false   # never spend tokens on health probes
```

Key design decisions in this config:
- **No silent fallbacks on lesson aliases.** If `chat-small` fell back to another model, lessons 1–7 would attribute measured metrics to the wrong model. Fallbacks exist only on `chat-resilient` and `demo-broken-primary`. `chat-large-backup` is the fallback for `chat-large` in the *manual* sense (`.planning/decisions.md`): if `kimi-k3.1-pro` is down or misbehaves, the lab remaps its `generator_large` role to `chat-large-backup` in `lab/config/models.toml`, and provenance records the model that actually served. An automatic router fallback would be blocked by the lab's per-call model check (lab E11) anyway.
- **Fallback demo, controlled by config.** `LITELLM_DEMO_PRIMARY_API_BASE` defaults to `http://127.0.0.1:9/v1`: connection refused inside the LiteLLM container, an instant `APIConnectionError`, then the fallback to `chat-small-backup`. Setting it to `${OPENCODE_BASE_URL}` "repairs" the primary, so lesson 8 can show both states. It is deterministic, free (no wasted upstream call) and needs no extra service. A **timeout** case, if lesson 8 wants it, uses the same knob with a non-routable address (`http://192.0.2.1/v1`, RFC 5737 TEST-NET-1) so the 5 s `timeout` fires and the fallback follows; also free. No 429 stub container (decided).
- **No gateway-side retries** (`num_retries: 0`): the lab retries transport errors itself and excludes that time from latency.
- **Cache opt-in only** (`default_off`), so lessons 1–7 latency/cost metrics are never contaminated.
- **Prices in `model_info`.** LiteLLM's built-in price map does not know `openai/<opencode-id>` pairs. Without these prices, cost in Langfuse would be 0. The capture date stays in the YAML comment. `lab/config/pricing.toml` is the source of truth for lesson cost and must carry the same numbers (the lab's `doctor` warns on drift). The `deepseek-v4.1-flash` price is a temporary discount; when it expires, update both files in one commit.
- **Aliases are discoverable.** The lab reads `GET /model/info` (master key) to record alias → upstream model id in lesson provenance. `/model/info` reports `litellm_params.model` with the provider prefix (`openai/deepseek-v4.1-flash`, `huggingface/BAAI/bge-reranker-base`); the lab strips the first path segment to get the upstream id.
- **Guardrails.** Not configured here. Lesson 8's plan adds a `guardrails:` block (with `default_on: false`) and mounts `infra/litellm/guardrails/`. The infra reserves the mount path only.
- **No LiteLLM DB** (decided; lesson 8 adds one only if its plan proves it needs it). Virtual keys, budgets and the admin UI need Postgres. Rate limits (`rpm`/`tpm` per deployment), fallbacks and cache all work without it. Budget enforcement is the lab's job (lab spec §5.8), backed by the OpenCode Console account budget.

**`infra/postgres-lab/init/001-extensions.sql`**: `CREATE EXTENSION IF NOT EXISTS vector;` and `CREATE EXTENSION IF NOT EXISTS pg_trgm;` (cheap, useful for lesson 2/3 text matching). It runs only on an empty data dir, which is documented. Lesson schemas belong to the lab.

**`infra/clickhouse/config.d/langfuse-small.xml`**: TTL (7 days) on `system.*_log` tables, which have no TTL by default and are the main cause of disk growth per Langfuse docs, and `max_server_memory_usage_to_ram_ratio` ≈ 0.75 of the 2 GB container limit, plus smaller mark/uncompressed caches. The exact keys get verified against ClickHouse 26.3 docs in V1.

### Layer 4: Presentation & entrypoints

**Root `Makefile`**, extending the existing file (`INFRA_COMPOSE := docker compose --project-directory infra --env-file .env -f infra/compose.yaml`; `TEI_TAG` derived from `uname -m`, overridable; `$(COMPOSE)` below means `$(INFRA_COMPOSE)`):

| Target | Behaviour |
|---|---|
| `infra-preflight` | `uv run --no-project --python 3.12 python infra/smoke.py --preflight`. Validates `.env` (Layer 1 `validate_env`) and checks that ports 3000/3030/4000/5433/8080/9090 are free (unless held by our own containers). Exit 2 with an actionable list on errors. |
| `infra-up` | preflight → `$(COMPOSE) up -d --wait --wait-timeout 600` → prints URLs (Langfuse UI + login email, LiteLLM, Postgres DSN) and reminds you to run `make infra-smoke`. |
| `infra-down` | `$(COMPOSE) down`. Data kept. |
| `infra-reset` | Asks for confirmation (`CONFIRM=1` skips the prompt) → `$(COMPOSE) down -v --remove-orphans` → removes `infra/data/*` except `tei-models/`, to avoid re-downloading ~1 GB (`RESET_MODELS=1` removes it too). |
| `infra-status` | `$(COMPOSE) ps` + `smoke.py --health-only` (container health + health endpoints, no API calls). |
| `infra-health` | Alias of `infra-status`. |
| `infra-logs` | `$(COMPOSE) logs -f --tail=200 $(SERVICE)`; `SERVICE` is optional. |
| `infra-smoke` | Full smoke (§4.3). |
| `infra-test` | `uv run --no-project --python 3.12 --with pytest pytest -q -o pythonpath=infra infra/tests` (Layer 1 + 2 tests; `pythonpath=infra` makes `import tools` work, and the explicit path keeps pytest away from `contract/` and `lab/` tests). |
| `infra-config` | `$(COMPOSE) config -q`: validates compose interpolation. CI-safe (run with `.env.example` copied to `.env`). |
| `infra-pull` | `$(COMPOSE) pull`. |

**`infra/smoke.py`** is the CLI with flags `--preflight`, `--health-only`, `--json`, `--env-file PATH` (default `.env`). Its output is one line per check, `PASS|FAIL|SKIP <id> <duration> <detail>`, then a SKIP banner, e.g.:

```
SKIP  llm.chat        OPENCODE_API_KEY not set
SKIP  llm.embed       OPENCODE_API_KEY not set
...
3 LLM checks skipped: OPENCODE_API_KEY is empty in .env.
All non-LLM services are healthy. Add the key and re-run `make infra-smoke`.
```

## 3. Files Impacted

### 3.1 Files to create

| Path | Responsibility |
|---|---|
| `infra/compose.yaml` | All services, healthchecks, limits, bind mounts, internal network `applied-ai`. |
| `infra/litellm/config.yaml` | Aliases, prices, callbacks, cache, fallbacks (§2 Layer 3). |
| `infra/postgres-lab/init/001-extensions.sql` | `vector`, `pg_trgm`. |
| `infra/clickhouse/config.d/langfuse-small.xml` | System-log TTL + low-memory tuning. |
| `infra/tools/__init__.py` | Package marker. |
| `infra/tools/derivers.py` | Layer 1 pure functions. |
| `infra/tools/runner.py` | Layer 2 orchestration + polling. |
| `infra/tools/probes.py` | Layer 3 HTTP / docker / socket adapters. |
| `infra/tools/fixtures.py` | Smoke inputs (rerank docs, prompts), §4.3. |
| `infra/smoke.py` | Layer 4 CLI. |
| `infra/tests/test_derivers.py` | Unit tests for every deriver. |
| `infra/tests/test_runner.py` | Runner with fake probes and a fake clock. |
| `.github/workflows/infra.yml` | CI: `make infra-test` + `make infra-config` (with `.env.example` copied to `.env`) on changes to `infra/**`, `.env.example`, the workflow. No Docker daemon, no secrets. Independent of `contract.yml`. |
| `infra/scripts/gen-secrets.sh` | Prints fresh values for every secret (`openssl rand`) to paste into `.env`. Never writes files. |
| `infra/README.md` | Runbook: prerequisites (Docker memory), first start, URLs + credentials location, reset semantics, alias table, lesson-8 knobs, troubleshooting (key mismatch, ports, TEI first download). |
| *(VPS phase)* `infra/compose.vps.yaml` | Overlay: adds `caddy`, removes host ports except 80/443, sets `AUTH_DISABLE_SIGNUP=true`. |
| *(VPS phase)* `infra/caddy/Caddyfile` | TLS + reverse proxy for Langfuse (+ MinIO media host if needed). |
| *(VPS phase)* `infra/scripts/backup.sh`, `infra/scripts/restore.sh` | Dumps + offsite sync (§6). |

### 3.2 Files to modify

| Path | Change |
|---|---|
| `Makefile` (root; already exists with `contract-*` targets) | Append the `infra-*` targets (§2 Layer 4). Follow the existing conventions: add them to `.PHONY`, give each a `## description` so `make help` lists it, and use an `INFRA_COMPOSE :=` variable like the existing `CONTRACT :=`. Do not touch the `contract-*` targets. |
| `.env.example` | Replace with the full variable list in §3.3, which is the single combined list for the root `.env` (infra + lab sections). The site's build variables are not in the root file; they live in `site/.env.example` (site plan §3.6). |
| `.gitignore` | No change: `infra/data/` is already ignored. Add `infra/.pytest_cache/` only if `.pytest_cache/` does not already cover it (it does). |
| `AGENTS.md` | No change. Optionally, after implementation, add one line pointing to `make infra-up` / `infra/README.md`. |

### 3.3 `.env.example` — complete variable list

Defaults are **local-dev only**. In VPS mode, `validate_env` refuses them.

| Variable | Example / default | Required | Used by | Notes |
|---|---|---|---|---|
| **Upstream LLM** |||||
| `OPENCODE_API_KEY` | *(empty)* | no | litellm | Empty → LLM checks SKIP. |
| `OPENCODE_BASE_URL` | `https://opencode.ai/zen/v1` | yes | litellm | Decided (`.planning/decisions.md`). Documented alternative if calls fail: `https://opencode.ai/inference/openai/v1`. |
| **LiteLLM gateway** |||||
| `LITELLM_MASTER_KEY` | `sk-local-dev` | yes | litellm, lab, smoke | Must start with `sk-`. |
| `LITELLM_BASE_URL` | `http://localhost:4000` | yes | lab, smoke | |
| `LITELLM_CACHE_REDIS_PASSWORD` | `local-dev-cache` | yes | litellm, litellm-cache | |
| `LITELLM_DEMO_PRIMARY_API_BASE` | `http://127.0.0.1:9/v1` | yes | litellm | Lesson 8 fallback switch. Set to the OpenCode URL to "repair". |
| **Langfuse (client side: lab, smoke, LiteLLM)** |||||
| `LANGFUSE_HOST` | `http://localhost:3000` | yes | smoke, LiteLLM convention | Must equal `LANGFUSE_BASE_URL`. Inside the LiteLLM container compose overrides it with the internal URL. |
| `LANGFUSE_BASE_URL` | `http://localhost:3000` | yes | lab (Langfuse Python SDK v5 reads this name) | |
| `LANGFUSE_PUBLIC_KEY` | `pk-lf-local-dev-0000` | yes | lab, litellm, headless init | Also seeds `LANGFUSE_INIT_PROJECT_PUBLIC_KEY`. |
| `LANGFUSE_SECRET_KEY` | `sk-lf-local-dev-0000` | yes | lab, litellm, headless init | Also seeds `LANGFUSE_INIT_PROJECT_SECRET_KEY`. |
| **Langfuse (server side)** |||||
| `LANGFUSE_PUBLIC_URL` | `http://localhost:3000` | yes | langfuse (`NEXTAUTH_URL`), lab | VPS: `https://langfuse.<domain>`. The lab builds `trace_url` from it only when it is `https://`, so local runs publish `trace_url: null`. |
| `LANGFUSE_NEXTAUTH_SECRET` | `local-dev-nextauth-secret` | yes | langfuse-web | `openssl rand -base64 32`. |
| `LANGFUSE_SALT` | `local-dev-salt` | yes | langfuse | |
| `LANGFUSE_ENCRYPTION_KEY` | `0000…0000` (64 hex) | yes | langfuse | `openssl rand -hex 32`. |
| `LANGFUSE_DB_PASSWORD` | `local-dev-langfuse-db` | yes | langfuse-postgres, langfuse | |
| `LANGFUSE_CLICKHOUSE_PASSWORD` | `local-dev-clickhouse` | yes | langfuse-clickhouse, langfuse | User fixed: `clickhouse`. |
| `LANGFUSE_REDIS_PASSWORD` | `local-dev-redis` | yes | langfuse-redis, langfuse | |
| `LANGFUSE_MINIO_PASSWORD` | `local-dev-minio-secret` | yes | langfuse-minio, langfuse | Root user fixed: `minio`. |
| `LANGFUSE_MINIO_PUBLIC_URL` | `http://localhost:9090` | yes | langfuse-web | Browser-facing S3 endpoint for media uploads. |
| `LANGFUSE_AUTH_DISABLE_SIGNUP` | `false` | no | langfuse-web | `true` on VPS. |
| `LANGFUSE_INIT_ORG_ID` | `applied-ai` | yes | headless init | |
| `LANGFUSE_INIT_ORG_NAME` | `Applied AI Step by Step` | no | headless init | No quotes in `.env` (Compose quirk). |
| `LANGFUSE_INIT_PROJECT_ID` | `lab` | yes | headless init, smoke | |
| `LANGFUSE_INIT_PROJECT_NAME` | `lab` | no | headless init | |
| `LANGFUSE_INIT_PROJECT_RETENTION` | *(empty = forever)* | no | headless init | Keep forever: published `trace_url`s must not expire. |
| `LANGFUSE_INIT_USER_EMAIL` | `admin@example.com` | yes | headless init | UI login. |
| `LANGFUSE_INIT_USER_NAME` | `admin` | no | headless init | |
| `LANGFUSE_INIT_USER_PASSWORD` | `local-dev-password` | yes | headless init | |
| **Lab Postgres + pgvector** |||||
| `LAB_POSTGRES_USER` | `lab` | yes | lab-postgres | |
| `LAB_POSTGRES_PASSWORD` | `lab` | yes | lab-postgres | |
| `LAB_POSTGRES_DB` | `lab` | yes | lab-postgres | |
| `PGVECTOR_URL` | `postgresql://lab:lab@localhost:5433/lab` | yes | lab, smoke | Must agree with the three above. |
| **Reranker (TEI)** |||||
| `TEI_RERANK_MODEL` | `BAAI/bge-reranker-base` | yes | tei-rerank, litellm (doc only) | Low-RAM alternative: `cross-encoder/ms-marco-MiniLM-L-6-v2` (V4). If changed, also change `rerank` in `config.yaml`. |
| `TEI_RERANK_URL` | `http://localhost:8080` | no | lab (direct fallback path) | |
| `HF_TOKEN` | *(empty)* | no | tei-rerank, lab (dataset fetch) | Only if Hub download rate-limits. |
| **Lab (owned by `.planning/lab/spec.md` §8; listed here so the file has one layout)** |||||
| `LAB_MAX_USD` | `0.50` | no | lab | Default per-lesson cap for one `lab run` (`--max-usd` overrides). |
| `LAB_TOTAL_MAX_USD` | `5.00` | no | lab | Hard cap across all lesson runs, enforced against the committed spend ledger `lab/spend.jsonl`. |
| `LAB_MAX_TOKENS` | `5000000` | no | lab | Token cap per run (applies even to zero-priced models). |
| **Infra mode / VPS (phase 2)** |||||
| `INFRA_ENV` | `local` | yes | preflight | `local` or `vps`. |
| `INFRA_DOMAIN` | *(empty)* | vps | caddy | e.g. `example.dev`. |
| `ACME_EMAIL` | *(empty)* | vps | caddy | Let's Encrypt contact. |
| `BACKUP_REMOTE` | *(empty)* | vps | backup.sh | e.g. a restic repo URL. |
| `BACKUP_PASSWORD` | *(empty)* | vps | backup.sh | restic repo password. |

`TEI_TAG` is a Makefile variable derived from the architecture, not an `.env` entry.

## 4. Testing & Verification Strategy

### 4.1 Unit tests (Layer 1, `infra/tests/test_derivers.py`, in business language)
- `validate_env`: an example-derived env passes in local mode; a missing `LANGFUSE_SECRET_KEY` gives one error naming the var and the fix; `pk-` without `-lf-` gives an error; `LANGFUSE_ENCRYPTION_KEY` of 63 chars or with non-hex chars gives an error; `PGVECTOR_URL` port `5432` while infra publishes `5433` gives an error; an empty `OPENCODE_API_KEY` gives a warning, not an error; VPS mode with the example secrets gives one error per default secret; VPS mode with an `http://` public URL gives an error.
- `parse_dotenv`: comments, blank lines, quoted values, `=` inside a value (`postgresql://a:b@h/db?x=1`), duplicate keys.
- `plan_checks`: with no key, exactly the `requires_llm` checks are skipped with the standard reason; `health_only` excludes API checks; dependency ordering holds.
- `classify_http_failure`: Langfuse 401 → reset/keys message; upstream 401 → OpenCode key message; unknown 500 → truncated body.
- `make_traceparent`: format, lowercase hex, rejects all-zero bytes.
- `rerank_order_ok`, `cache_hit_observed`, `fallback_observed`: positive and negative cases from recorded real response headers (captured in V3/V5 and saved as fixtures).
- `summarize`: all pass → 0; pass+skip → 0 with banner; any fail → 1; preflight errors → 2.

### 4.2 Integration tests (Layers 2–3)
- `test_runner.py`: a dependency failure skips dependents; `poll` times out on a fake clock; one check's exception becomes a `fail`, not a crash.
- The live smoke run (`make infra-smoke`) *is* the integration test of compose + config. It is not run in CI for now (no Docker in CI yet); `make infra-config` is CI-safe.

### 4.3 Realistic seed data (smoke fixtures in `infra/tools/fixtures.py`)
- **Rerank**: query `"What is the capital of the United States?"` with 4 documents (Carson City/Nevada; Saipan/Northern Mariana Islands; "Washington, D.C. is the capital of the United States."; capital punishment). Expected top index = 2. Public-domain style facts taken from the LiteLLM docs example; deterministic.
- **Chat**: system `"Reply with exactly the word: pong"`, user `"ping"`, `max_tokens: 5`, `temperature: 0`. The check asserts HTTP 200, non-empty content, `usage.total_tokens > 0` and non-zero `x-litellm-response-cost`. It does not assert the exact text, because models vary.
- **Embedding**: input `["pgvector stores embeddings", "Langfuse stores traces"]`. Expect 2 vectors of length 1024 (`bge-m3`) and cosine(v0, v1) < 0.99, i.e. not degenerate.
- **Trace**: the chat call carries `traceparent` (from `make_traceparent`) and `metadata.tags: ["infra-smoke"]`. The check polls the Langfuse public API (Observations v2: `GET /api/public/v2/observations?traceId=<id>`; endpoint verified against the server's OpenAPI in V6) until a generation with model `chat-small` / `deepseek-v4.1-flash` appears, ≤ 90 s.
- **Langfuse ingest round-trip (no key needed)**: smoke sends one OTLP/HTTP JSON span (or ingestion API event, per V6) with a fresh trace id, then polls the same read endpoint. This proves web → Redis → worker → ClickHouse/MinIO without the LLM.
- **Lab Postgres**: `compose_exec lab-postgres psql -tAc "select extversion from pg_extension where extname='vector'"` returns `0.8.7`. A TCP connect to `localhost:5433` succeeds (the lab's path).
- **Cache (key needed)**: the same chat request twice with `"cache": {"use-cache": true}` → `cache_hit_observed`. A third request without opt-in carries no cache key.
- **Fallback (key needed)**: `demo-broken-primary` chat → 200 and `fallback_observed(..., "chat-small-backup")`.

Full smoke check list, in order: `preflight.env`, `docker.services_healthy`, `langfuse.health`, `langfuse.worker_health`, `langfuse.auth` (project id = `LANGFUSE_INIT_PROJECT_ID`), `langfuse.ingest_roundtrip`, `minio.bucket`, `clickhouse.ping` (via exec), `labdb.vector_ext`, `labdb.tcp`, `litellm.liveliness`, `litellm.aliases` (= `expected_aliases()`), `litellm.cache_ping`, `rerank.via_gateway`, `llm.chat`*, `llm.embed`*, `llm.trace_in_langfuse`*, `llm.cache_opt_in`*, `llm.fallback_demo`* (* = `requires_llm`). Cost per full run: < $0.001.

### 4.4 Non-functional verification
- **RAM**: after `infra-up` + one smoke run, `docker stats --no-stream`; record the steady-state total in `infra/README.md`. Target ≤ 5.5 GB.
- **Restart idempotence**: `infra-down && infra-up`; the earlier smoke trace is still queryable; no duplicate org/project.
- **Cold start**: time `infra-up` on an empty `infra/data` (expected 2–6 min, dominated by image pulls + TEI model download).

## 5. Resource Budget (small VPS)

| Service | Mem limit | Expected steady RSS (light, single user) |
|---|---|---|
| langfuse-web | 1.5 GB | 500–800 MB |
| langfuse-worker | 1.5 GB | 300–600 MB |
| langfuse-clickhouse | 2.0 GB | 500 MB–1.2 GB |
| langfuse-postgres | 512 MB | 80–150 MB |
| langfuse-redis | 256 MB | 10–30 MB |
| langfuse-minio | 512 MB | 100–200 MB |
| lab-postgres | 1.0 GB | 100–300 MB |
| litellm (1 worker) | 1.5 GB *(was 1.0; measured ~1 GiB at boot)* | measured 830 MiB–1.0 GiB |
| litellm-cache | 128 MB | 5–70 MB |
| tei-rerank (bge-reranker-base) | 2.5 GB *(was 1.5; see §9)* | measured 1.93 GiB (188 MiB with MiniLM-L-6) |
| tei-model-fetch (one-shot) | 256 MB | exits after streaming the model |
| **Total** | **≈ 11.4 GB ceiling** | **measured ≈ 5.5 GiB** |

- **Local**: raise Docker Desktop memory from 7.75 GiB to ≥ 10 GiB (the host has 48 GB).
- **VPS**: minimum 4 vCPU / 8 GB RAM + 4 GB swap / 80 GB SSD. Comfortable: 16 GB. Images ≈ 3.5–4.5 GB, the TEI model ≈ 1.1 GB, and the rest is trace and lesson data.
- ARM VPS (e.g. Ampere) works: all images are multi-arch or have an arm64 TEI tag.

## 6. VPS Phase (later; not blocking phase 1)

- **Topology**: `compose.yaml` + `compose.vps.yaml` overlay. Caddy `2.11.9-alpine` is the only service publishing ports (80/443). The overlay removes every other host port.
- **Public**: `https://langfuse.<INFRA_DOMAIN>` → `langfuse-web:3000`. `LANGFUSE_PUBLIC_URL` is set to it, so `get_trace_url()` returns https links (contract L20). Signup is disabled; only the init admin logs in; public traces are viewable logged-out. No media host: lessons never upload media to traces (decided).
- **Private**: LiteLLM, lab Postgres, TEI and the Langfuse internals are never public. Lab access from the laptop goes through **Tailscale** (preferred) or `ssh -L 4000:… -L 5433:…`. LiteLLM's master key is the second line of defence.
- **trace_url workflow**: the lab runs a lesson against the VPS Langfuse, calls `set_current_trace_as_public()` per step variant, and writes `get_trace_url()` into `steps[].trace_url`. Local-run traces never get a `trace_url`. Migrating local traces to the VPS is out of scope: re-run the lesson.
- **Backups** (published links depend on them): nightly `pg_dump` of both Postgres DBs; ClickHouse `BACKUP DATABASE default TO Disk/S3` (or `clickhouse-backup`); MinIO bucket mirror; everything pushed with **restic** to `BACKUP_REMOTE` (e.g. B2 / Hetzner Storage Box). Retention 7 daily + 4 weekly. A restore drill on a scratch VM is part of the VPS acceptance (Scenario 15).
- **Hardening**: firewall (ufw) allows 22/80/443 only; unattended upgrades; regenerate every secret with `gen-secrets.sh` (preflight in `INFRA_ENV=vps` refuses the defaults); Langfuse retention off for the published project.

## 7. Resolved Questions (`.planning/decisions.md`, 2026-11-30)

1. **Langfuse v4** (v4.88.0), not v3.
2. **OpenCode base URL** stays `https://opencode.ai/zen/v1`; no preflight warning. `/inference/openai/v1` is the fallback only if calls fail.
3. **Models per alias** (binding table): `chat-small=deepseek-v4.1-flash`, `chat-small-backup=muse-wonder-1.0`, `chat-large=kimi-k3.1-pro`, `chat-large-backup=gpt-6-luna`, `judge=gpt-6-luna`, `embed=bge-m3` (1024 dims), `rerank=BAAI/bge-reranker-base` on TEI CPU; `chat-resilient` and `demo-broken-primary` sit on top of `chat-small`. All ids verified on `GET https://opencode.ai/zen/v1/models` (2026-11-30).
4. **BM25** is computed in the lab (in-process); `lab-postgres` stays plain pgvector.
5. **No LiteLLM database** unless the lesson 8 plan proves it needs one.
6. **Fallback demo**: connection-refused primary, plus the free TEST-NET timeout variant of the same knob if lesson 8 wants it. No stub container.
7. **No media uploads** in traces.
8. **The lab runs on the laptop** against local Docker infra, so published lessons have `trace_url: null` until a public VPS Langfuse exists. The VPS phase stays planned but is not on the launch path.
9. **Reranker**: `BAAI/bge-reranker-base`.

User action outside the repo: raise Docker Desktop memory to ≥ 10 GiB before the first full `make infra-up`.

## 8. Decision Log

- **Embeddings → OpenCode via the LiteLLM `embed` alias** (`bge-m3`, 1024 d, $0.01/M tokens, open weights). Verified available. Cost is trivial, there is zero extra RAM, and all calls go through one gateway, so all costs land in Langfuse. Rejected: a TEI embedding container (+300 MB–2 GB RAM for no gain while OpenCode serves embeddings); fastembed in the lab (bypasses the gateway, so no traces or cost tracking). Keyless offline embeddings are *not* a goal, because the lab needs the key for chat anyway.
- **Rerank → TEI CPU container, via the LiteLLM `rerank` alias.** OpenCode has no rerank models. A container keeps torch/ONNX out of the lab venv, is swappable by env, is reachable through the gateway (one entrypoint, traced) and also works without `OPENCODE_API_KEY`. Fallback if the LiteLLM↔TEI adapter misbehaves (V3): the lab calls `TEI_RERANK_URL/rerank` directly. Rejected: sentence-transformers cross-encoder in the lab (multi-GB torch install, no trace).
- **Two Redis instances** (queue `noeviction` vs cache LRU).
- **No fallbacks on lesson aliases** (metric honesty).
- **Opt-in cache** (metric honesty).
- **Model ids in `config.yaml`, not `.env`** (versioned, reviewable, recorded in provenance; `.env` holds only secrets and URLs).
- **Namespaced `.env` variables** (shared root `.env` with the lab).
- **Smoke toolkit in stdlib Python** (testable derivers, no deps, runs via `uv run --no-project`).

## 9. Implementation Record (2026-11-30)

Implemented as planned, with these deviations, each found by a spike or live run:

1. **Make targets live in `infra/infra.mk`**, included by the root `Makefile` (`-include infra/infra.mk`), not appended to it. Root file untouched (ownership split between infra, lab and site agents).
2. **New one-shot `tei-model-fetch`** (`infra/tei/fetch-model.sh`, TEI image, `curl`). TEI 1.10's built-in hub downloader buffers the Xet-backed 1.1 GB `onnx/model.onnx` in RAM and was OOM-killed even at a 4 GiB limit. The script streams the files into the HF cache layout (`models--BAAI--bge-reranker-base/{refs/main,snapshots/<sha>}`), and TEI then loads from the cache with `--model-id BAAI/bge-reranker-base` unchanged. It is idempotent (a `.complete` marker means no network on restart) and kept across `infra-reset`. The stack is now 10 long-running + 2 one-shot services.
3. **TEI memory:** `bge-reranker-base` on ONNX/CPU needs 1.9 GiB steady with `--max-batch-tokens 2048 --max-client-batch-size 64 --tokenization-workers 2` (5.6 GiB with TEI defaults; 1024 tokens gives no further gain). Limit raised to 2.5 GiB. The model choice is binding (`.planning/decisions.md`), so it was kept; MiniLM-L-6 (188 MiB) stays the documented low-RAM alternative.
4. **LiteLLM limit 1 → 1.5 GiB:** measured 1023 MiB right after boot and 830 MiB steady.
5. **ClickHouse:** `opentelemetry_span_log` gets no `<ttl>`. Its default config sets `<engine>`, and the server refuses to start with both.
6. **Langfuse web/worker get `HOSTNAME=0.0.0.0`** so their `127.0.0.1` healthchecks reach the Next/Express server. The official compose has no healthchecks for them.
7. **Langfuse v4 is `events_only`:** `/api/public/traces/{id}`, `/api/public/observations` and `/api/public/ingestion` are disabled for reads. The smoke test writes via OTLP JSON (`POST /api/public/otel/v1/traces`, header `x-langfuse-ingestion-version: 4`) and reads via `GET /api/public/v2/observations?traceId=`.
8. **Extra checks:** `rerank.health` (health-only), `rerank.direct` (Scenario 6, direct path) and `litellm.trace_export`. The last one sends the gateway rerank call with a `traceparent` and finds its GENERATION in Langfuse, which proves gateway → Langfuse OTel export without an LLM key.
9. **Extra derivers:** `services_health_issues(states)` (the verdict on `docker compose ps -a` rows, kept out of the adapter) and `cosine(a, b)` (embedding non-degeneracy).
10. **`classify_http_failure`:** without a DB, LiteLLM answers an unknown master key with **400 `No connected db.`**, so that body maps to "LiteLLM rejected LITELLM_MASTER_KEY". The alias rule matches `Invalid model name`, and upstream auth matches 401 / `AuthenticationError`.
11. **`infra-test`** adds `-p no:cacheprovider`. The CI workflow runs exactly the two planned steps.
12. **Check implementations** live in `infra/tools/probes.py` (`LiveProbes.run_check`), the Layer 3 adapter that the runner's `Probes` protocol injects.

### 9.1 OpenCode Go migration (2026-11-30)

This supersedes the Zen-era text above (base URL, `muse-wonder-1.0`, `bge-m3`, Zen doc prices). Binding source: the `.planning/decisions.md` bullets "Provider is OpenCode Go", "Embeddings", "Reasoning off", "Cost metric" and "OpenCode access". Outcomes are in todo.md V8.

1. `OPENCODE_BASE_URL=https://opencode.ai/inference/go/openai/v1`. Aliases: `chat-small-backup = glm-5.3-flash`, `embed = qwen3-embedding-8b`, with the gateway forcing `dimensions: 1024` (needs `allowed_openai_params: [dimensions]` in LiteLLM 1.111.1). The lab may send `dimensions` too.
2. `model_info` and `lab/config/pricing.toml` hold Go **list** prices from `GET /inference/go/v1/models`. LiteLLM's response cost equals Go's `usage.opencode.list_cost`.
3. Every OpenCode deployment sends `User-Agent: applied-ai-lab/0.1` and defaults to `reasoning_effort: none`.
4. **`x-opencode-session` is required by Go** (400 `MissingSessionID` without it). The gateway forwards the client's header (`forward_client_headers_to_llm_api`). The smoke sends one per run, and `classify_http_failure` names the header. **The lab must send it on every chat and embedding call.**

### 9.2 OpenRouter as second provider (2026-11-30)

Binding source: the `.planning/decisions.md` bullet "OpenRouter as second provider". Outcomes are in todo.md V10.

1. `chat-small-backup` and the new `chat-alt` alias are `openrouter/google/gemini-3.1-flash-lite`. `glm-5.3-flash` is dropped: only the lesson-8 plan named it, and only as the resolved upstream of `chat-small-backup`. Lesson 8's fallback is now OpenCode → OpenRouter.
2. OpenRouter deployments pin `provider.only = [google-ai-studio]` with `allow_fallbacks: false` (via `extra_body`), send `HTTP-Referer` and `X-Title`, and default to `reasoning_effort: none`. They are priced at OpenRouter list prices although BYOK reports `cost: 0`.
3. Smoke checks are gated per provider key (`CheckSpec.requires_keys`). New checks: `alt.chat` (pinned provider, reasoning 0), `alt.json_schema` and `alt.tool_call`. `llm.fallback_demo` now needs only `OPENROUTER_API_KEY`. OpenRouter checks retry 429/5xx up to 3 times.
4. Lab: `AliasConfig.provider` (`opencode` | `openrouter`), `Env.openrouter_api_key`, and `lab doctor` reports `openrouter key` and skips probes whose provider key is empty. The `generator_alt` role now points at `chat-alt`.
