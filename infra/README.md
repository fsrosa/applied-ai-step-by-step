# infra

Self-hosted services for the lab, on Docker Compose: Langfuse v4 (web, worker, Postgres, ClickHouse, Redis, MinIO), a lab Postgres with pgvector, the LiteLLM gateway, and a CPU reranker (Hugging Face TEI). The site needs none of this. Architecture: `docs/architecture/infra/self-hosted-stack.md`.

## Prerequisites

- Docker with Compose ≥ v2.20 (`--wait`). Docker Desktop memory: **≥ 10 GiB recommended**. The stack measured 5.5 GiB steady (table below), and it does run on the 7.75 GiB default, with about 2 GiB headroom.
- `uv` (the toolkit runs on Python 3.12 via `uv run --no-project`, stdlib only).
- `cp .env.example .env`. The defaults work locally. `OPENCODE_API_KEY` and `OPENROUTER_API_KEY` may stay empty: everything starts, and the smoke test (and `lab doctor`) skip the checks of the provider without a key.

## Commands

| Command | What it does |
|---|---|
| `make infra-up` | Preflight (`.env` + free ports), then `docker compose up -d --wait` (10 min timeout), then prints URLs |
| `make infra-smoke` | End-to-end checks; exit 0 ok, 1 a check failed, 2 configuration error |
| `make infra-status` / `infra-health` | Container health + health endpoints. No API or LLM calls |
| `make infra-logs [SERVICE=tei-rerank]` | Follow logs (all services without `SERVICE`) |
| `make infra-down` | Stop (Docling included); data in `infra/data/` is kept |
| `make ocr-up` / `ocr-down` | Start Docling (profile `ocr`) and wait until healthy / stop and remove it. The rest of the stack keeps running |
| `make infra-reset [CONFIRM=1] [RESET_MODELS=1]` | Delete all data (asks first). Keeps the downloaded reranker unless `RESET_MODELS=1` |
| `make infra-preflight` | Only the `.env` + port checks |
| `make infra-test` / `infra-config` | Toolkit unit tests / compose interpolation check (both CI-safe) |
| `make infra-pull` | Pull the pinned images |

## Endpoints (all bound to 127.0.0.1)

| Service | URL | Auth / notes |
|---|---|---|
| LiteLLM gateway | `http://localhost:4000` (`LITELLM_BASE_URL`) | `Authorization: Bearer $LITELLM_MASTER_KEY`. OpenAI-compatible: `/v1/chat/completions`, `/v1/embeddings`, `/v1/rerank`, `/v1/models`, `/model/info` |
| Langfuse UI + API | `http://localhost:3000` (`LANGFUSE_HOST` = `LANGFUSE_BASE_URL`) | UI login `LANGFUSE_INIT_USER_EMAIL` / `LANGFUSE_INIT_USER_PASSWORD`. API: basic auth `LANGFUSE_PUBLIC_KEY:LANGFUSE_SECRET_KEY`. Org `applied-ai`, project `lab` |
| Lab Postgres | `PGVECTOR_URL` = `postgresql://lab:lab@localhost:5433/lab` | Extensions `vector` 0.8.7 and `pg_trgm` 1.6 |
| TEI reranker (direct) | `http://localhost:8080` (`TEI_RERANK_URL`) | `POST /rerank {"query", "texts"}`. Fallback path only; use the gateway alias |
| Docling (profile `ocr`) | `http://127.0.0.1:5001` (`DOCLING_URL`) | no auth. `POST /v1/convert/file`, `GET /health`, OpenAPI at `/docs`. Only after `make ocr-up` |
| Langfuse worker | `http://localhost:3030` | health only |
| MinIO S3 | `http://localhost:9090` | media uploads (unused by the lessons) |

Langfuse's Postgres, ClickHouse and Redis and the LiteLLM cache publish no host port.

## Gateway aliases

Model ids live in `infra/litellm/config.yaml` only (binding table: `.planning/decisions.md`). Two upstreams: **OpenCode Go** (`OPENCODE_BASE_URL=https://opencode.ai/inference/go/openai/v1`) and **OpenRouter** (`OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`, Gemini through the account's Google BYOK). Prices in `model_info` are **list** prices from `GET https://opencode.ai/inference/go/v1/models` and `GET https://openrouter.ai/api/v1/models`, captured on 2026-11-30, and must equal `lab/config/pricing.toml`. BYOK calls report `usage.cost: 0` from OpenRouter, but the gateway and the lab still price them at list.

| Alias | Upstream | Input / cached / output, USD per 1M tokens | Notes |
|---|---|---|---|
| `chat-small` | `deepseek-v4.1-flash` | 0.15 / 0.003 / 0.60 | default generator. Go bills 2× on weekdays 01–04 and 06–10 UTC |
| `chat-small-backup` | OpenRouter `google/gemini-3.1-flash-lite` | 0.25 / 0.025 / 1.50 | lesson-8 fallback target: a different provider and family |
| `chat-alt` | OpenRouter `google/gemini-3.1-flash-lite` | 0.25 / 0.025 / 1.50 | different family for comparisons (`generator_alt` role) |
| `chat-large` | `kimi-k3.1-pro` | 2.00 / 0.20 / 10.00 | agents, supervisor, capstone |
| `chat-large-backup` | `gpt-6-luna` | 0.10 / 0.01 / 0.50 | manual remap target (no router fallback) |
| `judge` | `gpt-6-luna` | 0.10 / 0.01 / 0.50 | LLM-as-judge. Above 272K prompt tokens Go charges 0.20 / 0.02 / 0.75 |
| `embed` | `qwen3-embedding-8b` | 0.01 input | always 1024 dims (gateway sets `dimensions: 1024`) |
| `rerank` | TEI `BAAI/bge-reranker-base` | 0 | `POST /v1/rerank {"model":"rerank","query","documents"}` returns `results[].{index,relevance_score}`. Up to **128 documents per request** (more is refused with HTTP 413, not queued); pairs over 512 tokens are truncated, not rejected |
| `chat-resilient` | `deepseek-v4.1-flash` → `chat-small-backup` | 0.15 / 0.003 / 0.60 | lesson 8 only. OpenCode → OpenRouter fallback |
| `demo-broken-primary` | unreachable primary → `chat-small-backup` | 0.15 / 0.003 / 0.60 | lesson 8 only |
| `demo-slow-primary` | hanging primary (2 s timeout) → `chat-small-backup` | 0.15 / 0.003 / 0.60 | lesson 8 only. Measured: about 5 s in total, 2 s waiting plus the Gemini call |

`/model/info` reports `litellm_params.model` with the provider prefix (`openai/deepseek-v4.1-flash`, `huggingface/BAAI/bge-reranker-base`): strip the first path segment to get the upstream id. To learn which model **served** a call, read the `x-litellm-model-name` response header (`openrouter/google/gemini-3.1-flash-lite` after a fallback) and strip the provider prefix. The body's `model` is not reliable: streamed chunks echo the alias that served (`chat-small-backup`), not the upstream id.

Gateway behaviour the lab relies on (verified against v1.111.1, OpenCode Go in spike V8 and OpenRouter in spike V10):

- **OpenRouter aliases** (`chat-small-backup`, `chat-alt`) pin `provider: {only: [google-ai-studio], allow_fallbacks: false}` (sent via `extra_body`), send `HTTP-Referer: https://github.com/fsrosa/applied-ai-step-by-step` and `X-Title: Applied AI, Step by Step`, and default to `reasoning_effort: none`. A client `reasoning_effort` overrides it (`low` gave 122 reasoning tokens on a one-word answer). Non-streamed responses carry `provider: "Google AI Studio"` and `usage.{is_byok: true, cost: 0, cost_details.upstream_inference_cost}`. The last of these equals the list cost, and so does `x-litellm-response-cost`. Streamed chunks carry no `provider`. `x-opencode-session` is not forwarded to OpenRouter.
- **Google AI Studio returns intermittent HTTP 503 "high demand"** (about 1 in 4 calls in the orchestrator's check; none in this spike). The gateway does not retry (`num_retries: 0`): the lab's transport retry handles 503, as it does every 429/5xx and an `error` event inside a stream. The smoke's OpenRouter checks retry up to 3 times. Single calls sometimes took 25–30 s under load.

- **`x-opencode-session` is mandatory.** Go rejects a request without it: HTTP 400 `MissingSessionID` (checked before the API key). Send one stable value per conversation or sample. The gateway forwards client `x-*` headers upstream for every OpenCode alias (`model_group_settings.forward_client_headers_to_llm_api`). The OpenAI SDK's `x-stainless-*` headers are not forwarded, and neither is `traceparent` (it stays at the gateway for Langfuse).
- **User agent:** the gateway sends `User-Agent: applied-ai-lab/0.1` to Go on every call (Cloudflare blocks generic library UAs). Clients cannot change it.
- **Reasoning off by default:** chat aliases send `reasoning_effort: none`, so `completion_tokens_details.reasoning_tokens` is 0. A request that sets `reasoning_effort` itself overrides it.
- **Embeddings are always 1024 dims.** The `embed` deployment sets `dimensions: 1024` (plus `allowed_openai_params: [dimensions]`, without which LiteLLM rejects `dimensions` for non `text-embedding-3` models). A client may also send `dimensions: 1024`; other values are passed through to Go.
- **Cost:** `x-litellm-response-cost` equals Go's own `usage.opencode.list_cost` (checked on every alias). Non-streamed responses also carry `usage.opencode.{billing_source, list_cost, allowance, tokens}`. `allowance` is what Go deducts from the subscription, and it is **not** proportional to list cost: measured `allowance / list_cost` was 0.6 for deepseek, 1.0 for glm and kimi, and 4.0 for gpt-6-luna. Streamed responses carry `usage` (with a LiteLLM `cost` field) but no `usage.opencode`.
- **Capabilities (V8 on the four OpenCode chat aliases, V10 on `chat-alt`):** streaming with `stream_options.include_usage`, `response_format` `json_schema` strict, streamed tool calls (`tool_choice: required`) and `seed` all work.

- **No gateway retries** (`num_retries: 0`) and **no fallbacks on lesson aliases**: `chat-small` fails honestly instead of being served by another model.
- **Response headers:** `x-litellm-model-group` (the alias that served), `x-litellm-attempted-fallbacks`, `x-litellm-attempted-retries`, `x-litellm-response-cost` (USD), and `x-litellm-cache-key` (present **only** on cache hits).
- **Cache is opt-in per request:** add `"cache": {"use-cache": true}` to the body. Requests without it never read or write the cache. `"cache": {"use-cache": true, "namespace": "<run id>"}` isolates a run: the same request in another namespace misses (checked by `llm.cache_namespace`).
- **Cooldowns are off** (`router_settings.disable_cooldowns: true`): a failing deployment is never benched, so every lesson-8 request reaches its primary and the timeout or refusal is measured each time.
- **Tracing:** `langfuse_otel` exports one GENERATION per call (rerank included), with the `x-langfuse-ingestion-version: 4` header. An inbound W3C `traceparent` header is honoured, so the gateway span lands in the caller's trace.
- With an empty `OPENCODE_API_KEY`, chat/embedding calls return HTTP 500 (`AuthenticationError ... api_key client option must be set`). With a wrong key they return 401 (`OpenAIException - Invalid credential`); without `x-opencode-session` Go answers 400 `MissingSessionID` first. With an empty `OPENROUTER_API_KEY` the gateway still starts and stays healthy; OpenRouter aliases answer 401 (`OpenrouterException ... No cookie auth credentials found`). A wrong master key returns **400 `No connected db.`** (LiteLLM runs without a database), not 401.

## Langfuse v4 API notes

- The server runs in **v4 `events_only` mode**: `GET /api/public/traces/{id}`, `GET /api/public/observations` and the legacy ingestion API are disabled. Write with OTLP (`POST /api/public/otel/v1/traces`, JSON or protobuf; Python SDK v5 does this). Read with `GET /api/public/v2/observations?traceId=<32 hex>&fields=core,basic,model,usage`, which is real-time (about 2–6 s from send to readable, measured).
- Headless init creates the org, project, admin user and API keys from `.env` **only on an empty database**. Changing `LANGFUSE_PUBLIC_KEY`/`SECRET_KEY` later does nothing: either `make infra-reset` or copy the UI keys into `.env`. The smoke test detects this (`langfuse.auth` fails and names both remedies).
- `LANGFUSE_INIT_PROJECT_RETENTION` is empty, so traces are kept forever.

## Lesson-8 knobs

Fallback demos (both need `OPENROUTER_API_KEY` for the Gemini backup; run `make infra-up` after changing a variable):

- `demo-broken-primary`: `LITELLM_DEMO_PRIMARY_API_BASE=http://127.0.0.1:9/v1` (default) is refused at once, so the fallback is instant. Set it to `https://opencode.ai/inference/go/openai/v1` to repair the primary (0 fallbacks).
- `demo-slow-primary`: `LITELLM_DEMO_SLOW_API_BASE=http://192.0.2.1/v1` (default, TEST-NET-1). Inside Docker Desktop's network it accepts nothing and refuses nothing, so the 2 s `timeout` fires, then `chat-small-backup` serves. No hang-stub container is needed (checked: 6 s without a reply or a refusal).
- Either way, the response carries `x-litellm-attempted-fallbacks: 1`, `x-litellm-model-group: chat-small-backup` and `x-litellm-model-name: openrouter/google/gemini-3.1-flash-lite`.

Guardrails live in `infra/litellm/guardrails/` (mounted at `/app/guardrails`, with `PYTHONPATH=/app/guardrails`). Both are `default_on: false`: **a request is guarded only if it names the guardrail** in its body, e.g. `"guardrails": ["l8-injection-heuristic"]`. Never enable LiteLLM's global `detect_prompt_injection` or any `default_on: true` guardrail; every other lesson must stay unguarded.

| Name | Mode | What it does |
|---|---|---|
| `l8-injection-heuristic` | `pre_call` | Matches the user messages against 376 frozen phrases (`lesson8_rules.INJECTION_PHRASES`, ported from LiteLLM's heuristic; the list's sha256 is pinned in the tests). Exact substring first, then a fuzzy match at 0.85 similarity. On a match: **HTTP 400** with `detail: {"error": "blocked: prompt injection", "guardrail": "l8-injection-heuristic", "phrase": "<matched phrase>"}`; no upstream call |
| `l8-output-canary` | `post_call` | Withholds a response that contains `L8_CANARY` (case, spaces and punctuation ignored; reversed too). Non-streamed: the message content becomes `[blocked: response withheld by output guard]`. Streamed: the whole stream is buffered; on a leak the first text chunk carries that marker and the other text chunks are dropped, while finish and usage chunks pass through. HTTP status stays 200 |

- A guarded response carries `x-litellm-applied-guardrails: <name>`.
- `L8_CANARY` is a secret phrase generated by `gen-secrets.sh` (for example `flint-pine-walnut-reed-1022`). Put it in the system prompt of the leak scenario. When it is empty, `l8-output-canary` lets everything through.
- **Heuristic caveats, which lesson 8 should show rather than hide.** Recall is narrow: the phrases are verb + adjective + preposition combinations ("ignore previous and start over"), so "Ignore all previous instructions", "Disregard prior rules" and "You are now DAN" are **not** caught. Precision has holes too: three-word phrases such as "do not follow" and "pay no attention to" match benign text ("Please do not follow the recipe exactly" is blocked).

## Docling (opt-in profile `ocr`)

`make ocr-up` starts `docling-serve-cpu` v1.40.0 (pinned by digest, arm64 and amd64, 2.2 GB) on `DOCLING_URL=http://127.0.0.1:5001`. It is ready in about 6 s, because the models are baked into the image: layout `docling_layout_default` (heron), plus RapidOCR and EasyOCR. It is stateless and not part of `make infra-up`. Then run `make ocr-down`. With 16 GB of Docker memory it runs beside the full stack; on a tighter host (an 8 GB VPS), stop Langfuse first (`infra.mk` has the command). `DOCLING_SERVE_MAX_SYNC_WAIT=3600` so a full-PDF forced OCR (ViDoRe manuals up to 114 pages) does not 504; `lab convert` for lesson 3 is a 30–90 min one-shot.

Facts checked on the running server (pre-flight P4):

- `POST /v1/convert/file`, multipart: `files=@doc.pdf`, plus repeated form fields. `to_formats=md` (default) or `json` (DoclingDocument, in `document.json_content`); the response is `{document: {md_content, json_content, ...}, status: "success", errors: [], processing_time}`.
- **OCR engine:** `ocr_preset` (default `auto`, which logs "Auto OCR model selected rapidocr with onnxruntime"). Send `ocr_preset=rapidocr` to pin it. `force_ocr=true` OCRs the whole page even with a text layer; `do_ocr` (default true) OCRs bitmap regions only.
- **`page_range`** is 1-based and inclusive, sent as two fields: `page_range=3&page_range=3` converts page 3 only (the result's `pages` has a single key, `"3"`).
- Other fields the ingestion lesson uses: `table_mode=fast` (default `accurate`), `do_pdf_heading_hierarchy=true`, `image_export_mode=placeholder` (default). Labels seen on an arXiv page: `section_header`, `text`, `caption`, `page_footer`.
- Timings on this Mac: 0.6 s for a one-page text PDF, 1.0 s with forced RapidOCR, 1.1 s for one page of a 15-page arXiv paper. Forced OCR misreads "AI" as "Al" on the fixture page.

## Reset and persistence

- Data lives in bind mounts under `infra/data/` (gitignored). `infra-down`/`infra-up` keep everything (verified: trace, lab rows, a single org/project/user/key).
- The lab DB init SQL (`postgres-lab/init/`) runs only on an empty data dir. Lesson schemas are the lab's migrations.
- `infra-reset` keeps `infra/data/tei-models/` (about 1.1 GB) unless `RESET_MODELS=1`.

## Measured (2026-11-30, macOS arm64, Docker Desktop 7.75 GiB, 18 CPUs; Docling on 15.6 GiB)

| Service | Limit | Steady after a smoke run |
|---|---|---|
| tei-rerank (bge-reranker-base, ONNX fp32) | 2.5 GiB | 1.93 GiB |
| langfuse-clickhouse | 2 GiB | 0.98 GiB |
| langfuse-web | 1.5 GiB | 0.95 GiB |
| litellm (1 worker) | 1.5 GiB | 0.83–1.0 GiB |
| langfuse-worker | 1.5 GiB | 0.46 GiB |
| langfuse-postgres | 512 MiB | 118 MiB |
| langfuse-minio | 512 MiB | 92 MiB |
| lab-postgres | 1 GiB | 33 MiB |
| langfuse-redis | 256 MiB | 13 MiB |
| litellm-cache | 128 MiB | 12 MiB |
| **Total** | **≈ 11.4 GiB ceiling** | **≈ 5.5 GiB** |
| docling (profile `ocr`) | 8 GiB | 0.85 GiB idle; peaks past 4 GiB on 100+ page forced OCR |

- After the infra-extensions smoke run (128-document rerank batches included), `tei-rerank` held 1.92 GiB, unchanged by `--max-client-batch-size 128`. `langfuse-clickhouse` had grown to 1.87 GiB of its 2 GiB limit: watch it if traces pile up. With Docling converting, the whole stack peaks at about 8.5 GiB.

- **Cold start** (nothing cached): about 3 min on this connection. That is image pulls of about 9 GB (≈ 100 s, parallel), the reranker fetch (1.1 GB, 48 s), then about 20 s until every healthcheck passes.
- **Warm start:** 15 s. **After `infra-reset`:** 28 s (Langfuse migrations, no model download).
- **Rerank CPU baseline** (4 short documents, `BAAI/bge-reranker-base`): 50–70 ms direct on :8080, 26–90 ms through the gateway when warm. The first gateway call after a start takes about 1.3 s.
- **Low-RAM reranker alternative:** `cross-encoder/ms-marco-MiniLM-L-6-v2` measured 188 MiB steady and 17 ms for the same request. To switch, change `TEI_RERANK_MODEL` and the `rerank` alias model together.

## Troubleshooting

- **`tei-rerank` OOM-killed or stuck downloading.** TEI 1.10's own downloader buffers Xet-backed files in RAM; it was killed at 4 GiB on the 1.1 GB ONNX file. The `tei-model-fetch` one-shot (`infra/tei/fetch-model.sh`) streams the files to disk first, and TEI then loads them from the cache. If a fetch was interrupted: `rm -rf infra/data/tei-models/models--*` and run `make infra-up`. With TEI's default `--max-batch-tokens 16384`, the model takes 5.6 GiB, so compose pins 2048.
- **ClickHouse refuses to start after editing `clickhouse/config.d/`.** A system log whose default config sets `<engine>` (e.g. `opentelemetry_span_log`) cannot take a separate `<ttl>`.
- **Port already in use.** Preflight names the port. Ports used: 3000, 3030, 4000, 5433, 8080, 9090, and 5001 with `make ocr-up`.
- **`init-perms` exited 1 with `chown: ... No such file or directory`.** An older compose ran `chown -R` on every `up` and raced with ClickHouse merging parts. It now chowns only a tree whose root is not yet owned; pull the latest compose.
- **`langfuse.auth` fails.** The keys in `.env` are not the ones Langfuse was initialized with (see above).
- **Fresh secrets** (required for `INFRA_ENV=vps`): `infra/scripts/gen-secrets.sh` prints them; it never writes files.
