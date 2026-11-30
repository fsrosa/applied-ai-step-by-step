# Architecture: Self-Hosted Infra

Current state of `infra/` (implemented 2026-11-30). Living copy: `docs/architecture/infra/self-hosted-stack.md`.

## 1. Context

The site is static and replays committed lesson JSON; it has no runtime dependency on infra. Infra serves only the lab, which runs lessons offline and exports JSON.

```mermaid
flowchart LR
  subgraph Author machine or VPS
    LAB[lab - Python, uv]
    subgraph infra [infra - Docker Compose]
      GW[LiteLLM gateway :4000]
      LF[Langfuse :3000]
      DB[(Lab Postgres + pgvector :5433)]
      RR[TEI reranker CPU :8080]
      DOC[Docling OCR + layout :5001, profile ocr]
    end
  end
  OC[("OpenCode Go, opencode.ai/inference/go/openai/v1")]
  OR[("OpenRouter, openrouter.ai/api/v1 - Gemini via Google BYOK")]
  LESSONS[lessons/*.json - committed]
  SITE[site - static on Vercel]
  READER((Reader))

  LAB -->|chat, embed, rerank| GW
  LAB -.->|lab convert, PDFs| DOC
  GW -->|chat + embeddings| OC
  GW -->|chat-alt, chat-small-backup| OR
  GW -->|rerank| RR
  GW -.->|OTel spans| LF
  LAB -.->|SDK traces| LF
  LAB <-->|vectors, datasets| DB
  LAB -->|export| LESSONS
  LESSONS --> SITE
  READER --> SITE
  READER -.->|optional trace_url, VPS only| LF
```

## 2. Components

```mermaid
flowchart TB
  subgraph net [docker network: applied-ai]
    direction TB
    subgraph gateway [Gateway]
      LITELLM[litellm v1.111.1]
      LCACHE[(litellm-cache redis 7.4.12, LRU 64MB, ephemeral)]
      TEI[tei-rerank 1.10.0 cpu, bge-reranker-base]
      FETCH[tei-model-fetch one-shot, curl]
    end
    subgraph obs [Langfuse v4.88.0]
      WEB[langfuse-web]
      WORKER[langfuse-worker]
      LPG[(langfuse-postgres 17.12)]
      CH[(langfuse-clickhouse 26.3.62.3)]
      LREDIS[(langfuse-redis 7.4.12, noeviction)]
      MINIO[(langfuse-minio, digest-pinned)]
    end
    LABDB[(lab-postgres pgvector 0.8.7 pg16)]
    DOCLING[docling-serve-cpu v1.40.0, profile ocr, stateless]
    PERMS[init-perms one-shot alpine]
  end

  LITELLM --> LCACHE
  LITELLM --> TEI
  LITELLM -.OTLP.-> WEB
  WEB --> LPG
  WEB --> CH
  WEB --> LREDIS
  WEB --> MINIO
  WORKER --> LREDIS
  WORKER --> CH
  WORKER --> LPG
  WORKER --> MINIO
  PERMS -.prepares dirs.-> CH
  PERMS -.prepares dirs.-> MINIO
  FETCH -.streams model to cache.-> TEI
```

| Component | Responsibility | Exposed to host | Persistence (`infra/data/…`) |
|---|---|---|---|
| LiteLLM | The only LLM entrypoint. Aliases → upstream models, prices, retries, lesson-8 fallbacks, opt-in cache, OTel export to Langfuse | `127.0.0.1:4000` | none (config is in git) |
| litellm-cache | Exact-match response cache, evicts old entries | no | none |
| TEI reranker | Cross-encoder scoring on CPU | `127.0.0.1:8080` | `tei-models/` (HF cache) |
| tei-model-fetch (one-shot) | Streams the reranker files into the HF cache with curl before TEI starts (TEI's own downloader is OOM-killed on the Xet-backed 1.1 GB ONNX file); no-op once cached | no | `tei-models/` |
| langfuse-web | UI, public API, OTLP ingest, headless init, public trace pages | `127.0.0.1:3000` (VPS: via Caddy) | — |
| langfuse-worker | Moves ingested events into ClickHouse | `127.0.0.1:3030` | — |
| langfuse-postgres | Users, orgs, projects, API keys, prompts, datasets | no | `langfuse-postgres/` |
| langfuse-clickhouse | Traces, observations, scores | no | `langfuse-clickhouse/`, `langfuse-clickhouse-logs/` |
| langfuse-redis | Ingestion queue + cache (must not evict) | no | `langfuse-redis/` |
| langfuse-minio | Raw event and media blobs (bucket `langfuse`) | `127.0.0.1:9090` | `langfuse-minio/` |
| lab-postgres | Lesson datasets, chunks, embeddings | `127.0.0.1:5433` | `lab-postgres/` |
| docling (profile `ocr`, `make ocr-up`) | PDF → markdown / DoclingDocument JSON with a layout model and RapidOCR, for `lab convert` only; models baked into the image | `127.0.0.1:5001` | none |

## 3. Request flow: one lab LLM call, traced end to end

```mermaid
sequenceDiagram
  autonumber
  participant Lab
  participant GW as LiteLLM
  participant C as litellm-cache
  participant OC as OpenCode
  participant LF as langfuse-web
  participant Q as langfuse-redis
  participant W as langfuse-worker
  participant CH as ClickHouse

  Lab->>Lab: start Langfuse span (SDK) -> trace id T
  Lab->>GW: POST /v1/chat/completions model=chat-small, traceparent=T
  alt request opted into cache
    GW->>C: lookup hash(request)
    C-->>GW: hit -> return cached (x-litellm-cache-key)
  end
  GW->>OC: POST chat/completions model=deepseek-v4.1-flash (no gateway retries)
  OC-->>GW: completion + usage
  GW-->>Lab: completion + cost headers
  GW--)LF: OTLP span (generation under T, llm_only scope, x-langfuse-ingestion-version 4)
  Lab--)LF: SDK spans for T (OTLP)
  LF->>Q: enqueue
  W->>Q: consume
  W->>CH: write observations
  Note over Lab,CH: Trace T now shows the lab steps and the gateway generation in one tree
  Lab->>LF: GET /api/public/v2/observations?traceId=T (real-time read path)
```

Langfuse v4 runs in `events_only` mode: OTLP is the write path and Observations API v2 the real-time read path; the legacy `/api/public/traces/{id}`, `/api/public/observations` and ingestion endpoints are disabled.

Rerank follows the same path, with `TEI` in place of OpenCode and no cache unless opted in. Embeddings follow the chat path.

## 4. Lesson-8 behaviour (designed in, off by default)

```mermaid
flowchart LR
  A[request model=demo-broken-primary] --> P{primary upstream reachable?}
  P -- no, default: LITELLM_DEMO_PRIMARY_API_BASE = 127.0.0.1:9 --> F[fallback to chat-small-backup, Gemini via OpenRouter]
  P -- yes, repaired: base = OpenCode --> S[served by primary]
  F --> R[200 + attempted_fallbacks >= 1]
  S --> R2[200 + attempted_fallbacks = 0]

  T[request model=demo-slow-primary] --> H{reply within 2 s?}
  H -- no, default: LITELLM_DEMO_SLOW_API_BASE = 192.0.2.1 hangs --> F

  B[request model=chat-small] --> E{upstream error?}
  E -- yes --> X[error returned: no silent model swap]
  E -- no --> OK[served by chat-small]
```

- Fallback chains exist only on `chat-resilient`, `demo-broken-primary` and `demo-slow-primary` (all `deepseek-v4.1-flash`, falling back to `chat-small-backup` = `google/gemini-3.1-flash-lite` on OpenRouter, a cross-provider fallback). `chat-large-backup` is a manual remap target for the lab, not a router fallback.
- `demo-slow-primary` points at TEST-NET-1 (`192.0.2.1`), which neither answers nor refuses inside Docker Desktop's network, so its 2 s timeout fires before the fallback. No stub container is needed.
- Cooldowns are disabled, so a failing primary is tried on every request and each timeout or refusal is measured.
- The cache is `default_off`: only requests with `{"cache": {"use-cache": true}}` read or write it; an optional `namespace` isolates runs.
- Guardrails `l8-injection-heuristic` (pre_call, HTTP 400) and `l8-output-canary` (post_call, replaces a response that leaks `L8_CANARY`) are custom classes in `infra/litellm/guardrails/`, `default_on: false`. They run only for requests that list them in `"guardrails": [...]`.

```mermaid
sequenceDiagram
  participant Lab
  participant GW as LiteLLM
  participant G as lesson8_guards
  participant OC as OpenCode
  Lab->>GW: chat, guardrails=[l8-injection-heuristic, l8-output-canary]
  GW->>G: pre_call: phrase match on user messages
  alt phrase matched
    G-->>Lab: 400 blocked: prompt injection (no upstream call)
  else clean
    GW->>OC: completion (stream)
    OC-->>G: chunks, buffered
    G-->>Lab: chunks unchanged, or the block marker if L8_CANARY leaked
  end
```

## 5. Startup and health dependencies

```mermaid
flowchart TB
  PERMS[init-perms: completed] --> CH[clickhouse: healthy]
  PERMS --> MINIO[minio: healthy]
  PERMS --> LABDB[lab-postgres: healthy]
  PERMS --> FETCH[tei-model-fetch: completed]
  FETCH --> TEI
  LPG[langfuse-postgres: healthy] --> WEB[langfuse-web: healthy]
  LREDIS[langfuse-redis: healthy] --> WEB
  CH --> WEB
  MINIO --> WEB
  LPG --> WORKER[langfuse-worker: healthy]
  LREDIS --> WORKER
  CH --> WORKER
  MINIO --> WORKER
  LCACHE[litellm-cache: healthy] --> GW[litellm: healthy]
  TEI[tei-rerank: started] --> GW
```

The gateway deliberately does **not** depend on Langfuse: tracing is best-effort. `make infra-up` uses `docker compose up --wait`, so it returns only when every healthcheck passes, or fails after 10 minutes.

## 6. Smoke test structure (layers)

```mermaid
flowchart LR
  CLI[smoke.py - Layer 4 CLI] --> RUN[runner.py - Layer 2: order, deps, polling]
  CLI --> DER[derivers.py - Layer 1: parse/validate env, plan, classify, summarize]
  RUN --> DER
  RUN --> PRB[probes.py - Layer 3: HTTP, docker compose ps/exec, sockets]
  MK[Makefile] --> CLI
```

Check order: preflight → container health → Langfuse (health, auth, ingest round-trip) → MinIO/ClickHouse → lab DB → LiteLLM (liveliness, aliases, cache ping) → rerank (health, direct, via gateway) → gateway trace export (rerank span found by its `traceparent` in Langfuse) → *[key required]* chat, embed, trace-in-Langfuse, cache opt-in, fallback demo. With no key, the bracketed checks are skipped with one explicit banner.

## 7. Configuration sources

| Source | Holds | In git |
|---|---|---|
| `.env` (from `.env.example`) | Secrets, URLs, init identities, mode | no |
| `infra/compose.yaml` | Images (pinned), wiring, limits, healthchecks, env mapping from namespaced `.env` names to upstream names | yes |
| `infra/litellm/config.yaml` | Alias → model ids (table in `.planning/decisions.md`), prices, fallbacks, cache, callbacks | yes |
| `infra/clickhouse/config.d/*.xml` | System-log TTL, memory caps | yes |
| `infra/postgres-lab/init/*.sql` | Extensions (first boot only) | yes |
| `Makefile` | `TEI_TAG` by CPU arch, compose invocation | yes |

## 8. VPS topology (phase 2)

```mermaid
flowchart LR
  NET((Internet)) -->|443| CADDY[Caddy 2.11.9 TLS]
  CADDY -->|langfuse.domain| WEB[langfuse-web]
  CADDY -.->|media.domain, only if media uploads| MINIO[langfuse-minio]
  DEV[Author laptop] -->|Tailscale or SSH tunnel| GW[LiteLLM :4000]
  DEV -->|Tailscale or SSH tunnel| LABDB[(lab-postgres :5433)]
  DEV -->|HTTPS| CADDY
  subgraph VPS [VPS, no GPU, ufw: 22/80/443]
    CADDY
    WEB
    MINIO
    GW
    LABDB
    OTHERS[worker, ClickHouse, Redis x2, Postgres, TEI]
    BK[nightly backup: pg_dump x2, ClickHouse BACKUP, MinIO mirror -> restic]
  end
  BK -->|encrypted| OFF[(Offsite repo)]
```

- Public surface: Langfuse only (signup disabled; public traces readable logged-out).
- Published `trace_url`s depend on ClickHouse + Postgres surviving, so backups and the restore drill are part of VPS acceptance.

## 9. Resource envelope

Measured steady state ≈ 5.5 GiB across 10 containers (ceiling of limits ≈ 11.4 GiB). Largest are the reranker (1.9 GiB: ONNX fp32 weights are held twice), ClickHouse and Langfuse web, then LiteLLM (~0.85–1 GiB). Minimum VPS: 4 vCPU / 8 GB + 4 GB swap / 80 GB SSD; 16 GB comfortable. Per-service numbers: `infra/README.md`.
