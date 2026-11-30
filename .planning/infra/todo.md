# Todo: Self-Hosted Infra

## Preparation
- [x] P0. Open questions resolved by `.planning/decisions.md` (spec §7); grilled in `.planning/review-wave1.md`; `state: confirmed`.
- [ ] P1. Raise Docker Desktop memory to ≥ 10 GiB (currently 7.75 GiB). Confirm `docker compose version` ≥ v2.20 (`--wait` support; local is v5.1.1).
- [ ] P2. Re-check pinned versions right before implementing (they move weekly): Langfuse `4.88.0`, LiteLLM `v1.111.1`, TEI `1.10.0`, pgvector `0.8.7-pg16`, ClickHouse `26.3.62.3`, Postgres `17.12`, Redis `7.4.12`, Chainguard MinIO digest `sha256:fdbc0d5b…ae4`, Alpine `3.24.4`, Caddy `2.11.9-alpine`.
- [ ] P3. Diff our `compose.yaml` against the official `langfuse/langfuse` `docker-compose.yml` at tag `v4.88.0`, not `main`, and adopt any env changes.

## Verification spikes (assumptions to confirm before building on them)
- [ ] V1. ClickHouse 26.3 config keys for system-log TTL and memory ratio. Confirm the Chainguard MinIO runtime uid for `init-perms` chown.
- [ ] V2. Healthcheck binaries exist in each image: `wget` in the Langfuse images, `python` in LiteLLM, `curl` or an alternative in TEI, `mc` in MinIO, `redis-cli`, `pg_isready`. Adjust the commands.
- [ ] V3. LiteLLM `huggingface/` rerank provider with `api_base=http://tei-rerank:80` hits TEI's `/rerank` and maps the response. If not: write a small `custom_llm` adapter, or document that the lab calls TEI directly. Also check whether `langfuse_otel` emits spans for `/rerank`.
- [ ] V4. TEI loads `cross-encoder/ms-marco-MiniLM-L-6-v2` (the low-RAM alternative), and measure the RSS of both rerankers.
- [ ] V5. With an unreachable `api_base`, LiteLLM raises a connection error that triggers `fallbacks`. Record the exact response header names for attempted fallbacks / served model group / cache hit, then save real header captures as test fixtures.
- [ ] V6. Langfuse v4 public API: endpoint to read observations by trace id (`/api/public/v2/observations?traceId=`), endpoint to ingest one test span without the SDK (OTLP JSON vs `/api/public/ingestion`), and that an inbound W3C trace id becomes the Langfuse trace id. Check against the server's OpenAPI spec.
- [ ] V7. LiteLLM config: YAML anchors/`x-` top-level keys accepted, or inline them. `os.environ/` resolution in `api_base`. The proxy starts with an empty `OPENCODE_API_KEY`.
- [ ] V8. OpenCode via `openai/` provider on `https://opencode.ai/zen/v1`: streamed chat completions with `stream_options.include_usage` work for `deepseek-v4.1-flash`, `muse-wonder-1.0`, `kimi-k3.1-pro` and `gpt-6-luna`, including `response_format: json_schema` (strict) and `tools` (feeds lesson 1 and the lab's `doctor` probe). `gpt-6-luna` and `muse-wonder-1.0` are Responses-API models on OpenCode, so they go through the chat-completions translation: if it drops usage, tools or strict schema, record it and try the documented `https://opencode.ai/inference/openai/v1` base for those deployments before touching aliases. `embed` (`bge-m3`) returns 1024-dim vectors. Needs the key; cost < $0.01.

## Implementation Steps (Inside-Out)
- [ ] 1. **Layer 1 derivers + unit tests** (`infra/tools/derivers.py`, `infra/tests/test_derivers.py`): `parse_dotenv`, `validate_env` (local + vps), `plan_checks`, `classify_http_failure`, `make_traceparent`, `rerank_order_ok`, `cache_hit_observed`, `fallback_observed`, `summarize`, `expected_aliases`. Tests as listed in spec §4.1. `make infra-test` green.
- [ ] 2. **Layer 2 runner + tests** (`infra/tools/runner.py`, `infra/tests/test_runner.py`): ordered execution, dependency skip, `poll` with an injected clock, exception → `fail`.
- [ ] 3. **Layer 3 adapters** (`infra/tools/probes.py`): HTTP via `urllib`, `docker compose ps --format json`, `compose exec`, port probe.
- [ ] 4. **Layer 3 declarative infra**:
  - [ ] 4a. `infra/compose.yaml`: Langfuse stack (web, worker, Postgres, ClickHouse, Redis, MinIO) with healthchecks, limits, bind mounts, namespaced env mapping, `LANGFUSE_INIT_*` from `.env`, no `langfuse-ai-gateway`.
  - [ ] 4b. `init-perms` one-shot + `infra/clickhouse/config.d/langfuse-small.xml`.
  - [ ] 4c. `lab-postgres` + `infra/postgres-lab/init/001-extensions.sql`.
  - [ ] 4d. `litellm-cache`, `tei-rerank` (arch-based `TEI_TAG`), `litellm` + `infra/litellm/config.yaml` (alias table exactly as `.planning/decisions.md`, prices dated 2026-11-30, `langfuse_otel`, `default_off` cache, lesson-8-only fallbacks, `num_retries: 0`, `drop_params: false`, `background_health_checks: false`).
  - [ ] 4e. `make infra-config` passes (compose interpolation is valid with `.env.example` copied to `.env`).
- [ ] 5. **Layer 4 entrypoints**:
  - [ ] 5a. `infra/smoke.py` CLI (`--preflight`, `--health-only`, `--json`, `--env-file`), with fixtures in `infra/tools/fixtures.py`.
  - [ ] 5b. Root `Makefile` (extend the existing file; keep the `contract-*` targets, `.PHONY` and `## help` conventions): `infra-preflight`, `infra-up`, `infra-down`, `infra-reset` (confirm; keeps `tei-models/` unless `RESET_MODELS=1`), `infra-status`, `infra-health`, `infra-logs`, `infra-smoke`, `infra-test`, `infra-config`, `infra-pull`.
  - [ ] 5c. `infra/scripts/gen-secrets.sh` (prints only).
  - [ ] 5d. `.env.example` rewritten with every variable from spec §3.3 (infra and lab sections), grouped and commented. Keep `OPENCODE_BASE_URL=https://opencode.ai/zen/v1`.
  - [ ] 5f. `.github/workflows/infra.yml`: on changes to `infra/**`, `.env.example` or the workflow, run `make infra-test` and `cp .env.example .env && make infra-config` (no Docker daemon needed for `config`). Path filters must not overlap with `contract.yml` in a way that changes its behaviour (they are independent jobs).
  - [ ] 5e. `infra/README.md` runbook (prerequisites, URLs, credentials, aliases, lesson-8 knobs, reset semantics, troubleshooting, measured RAM + cold-start time).

## Verification & Polish
- [ ] Scenario 1: clean `infra/data`, no key → `make infra-up && make infra-smoke` exits 0 with the SKIP banner. Record the cold-start time.
- [ ] Scenario 5: broken `.env` → exit 2, all issues listed, no containers started. Port-conflict case too.
- [ ] Scenario 6: rerank fixture ranks Washington first, via the gateway and directly on :8080. Record latency.
- [ ] Scenario 3: down/up keeps traces, lab rows and the single org/project.
- [ ] Scenario 4: reset prompt refuses without confirmation. After reset, smoke passes with the same `.env` and the model is not re-downloaded.
- [ ] Scenario 10: `infra-status` makes no paid calls; `infra-logs SERVICE=…` works.
- [ ] Scenario 11: `docker stats --no-stream` total ≤ 5.5 GB; numbers go in the README.
- [ ] Scenario 12: change the Langfuse keys in `.env` → auth check fails with both remedies; dependents are skipped.
- [ ] Scenario 14: from the host, create a `vector(1024)` table + HNSW index via `PGVECTOR_URL`; Langfuse Postgres is not reachable from the host.
- [ ] *When the key arrives:* Scenarios 2, 7, 8, 9, 13 and spike V8.
- [ ] `make infra-test` green; `make infra-config` green; no secrets in tracked files (`git grep -n "sk-lf-\|pk-lf-"` hits only `.env.example` local defaults).
- [ ] Run `/review-wap`.
- [ ] Promote `architecture.md` to `docs/architecture/infra/self-hosted-stack.md`.

## Phase 2: VPS (after VPS access; not blocking)
- [ ] 6. `infra/compose.vps.yaml` overlay: Caddy `2.11.9-alpine` on 80/443 only, no other host ports, `LANGFUSE_AUTH_DISABLE_SIGNUP=true`, `LANGFUSE_PUBLIC_URL=https://langfuse.<domain>`.
- [ ] 7. `infra/caddy/Caddyfile`: TLS via ACME (`ACME_EMAIL`), `langfuse.<domain>` → `langfuse-web:3000`. No media host (no media uploads, decided).
- [ ] 8. Private access: Tailscale (or documented SSH tunnel) for LiteLLM :4000 and lab DB :5433; ufw 22/80/443.
- [ ] 9. Regenerate all secrets (`gen-secrets.sh`); `INFRA_ENV=vps` preflight passes.
- [ ] 10. `infra/scripts/backup.sh` / `restore.sh`: `pg_dump` ×2, ClickHouse `BACKUP`, MinIO mirror → restic (`BACKUP_REMOTE`), 7 daily + 4 weekly, systemd timer or cron.
- [ ] 11. Scenario 15: a public trace opens logged-out over HTTPS; external port scan shows only 22/80/443; restore drill on a scratch VM brings the trace back.
- [ ] 12. Lab contract hook (lab plan, not infra): mark step traces public and write `trace_url` only when `LANGFUSE_PUBLIC_URL` is `https://`.
