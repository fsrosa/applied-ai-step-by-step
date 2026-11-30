# Review wave 1: infra, lab, site

Date: 2026-11-30. Method: `grill-plan-wap` (top findings ranked by cost of being wrong), focused on cross-plan coherence. Binding inputs: `.planning/decisions.md`, `.planning/lesson-contract/spec.md`, the implemented `contract/` package (read, not edited).

Result: all three plans were edited in place and set to `state: confirmed`. `.planning/lesson-contract/`, `contract/` and `.planning/lesson-*` were not touched. No code, no commits.

Severity scale: **BREAKS** = fails in production or blocks a lesson; **SILENT** = wrong numbers or behaviour with no error; **OPS** = operational risk.

## 1. Cross-plan facts after reconciliation

| Topic | Single value now used by all plans |
|---|---|
| Aliases (LiteLLM `model_name` → OpenCode id) | `chat-small` → `deepseek-v4.1-flash`, `chat-small-backup` → `muse-wonder-1.0`, `chat-large` → `kimi-k3.1-pro`, `chat-large-backup` → `gpt-6-luna`, `judge` → `gpt-6-luna`, `embed` → `bge-m3` (1024 dims), `rerank` → TEI `bge-reranker-base` (CPU) |
| Gateway | LiteLLM 1.111.1, `OPENCODE_BASE_URL=https://opencode.ai/zen/v1`, `num_retries: 0` (lab owns retries), cache `default_off`, fallbacks only on lesson-8 aliases |
| Prices (per 1M tokens, captured 2026-11-30) | deepseek-v4.1-flash 0.12 / 0.48 / 0.0024 cached (60% promo; list 0.30 / 1.20 / 0.006); muse-wonder-1.0 4.00 / 20.00 / 0.20; kimi-k3.1-pro 2.00 / 10.00 / 0.20; gpt-6-luna (≤ 272K) 0.10 / 0.50 / 0.01; bge-m3 0.01. Same numbers in LiteLLM `model_info` and `lab/pricing.toml` (a test asserts equality) |
| Budget | `LAB_MAX_USD=0.50` per run, `LAB_TOTAL_MAX_USD=5.00` across runs, enforced by a committed append-only ledger `lab/spend.jsonl` |
| Langfuse | server v4.88.0; Python SDK `langfuse>=5,<6` reads `LANGFUSE_BASE_URL`; LiteLLM `langfuse_otel` reads `LANGFUSE_HOST`; both set to the same value and checked equal |
| Ports | Langfuse 3000, Grafana 3030, LiteLLM 4000, pgvector 5433, TEI 8080, Prometheus 9090; site dev 4321 |
| Env files | root `.env` / `.env.example` for infra and lab; `site/.env.example` for optional site build vars (no secrets, no analytics) |
| Makefile | existing `contract-*`; new `infra-*`, `lab-test` (`lab/tests` path only), `lab-check`, `lab-budget`, `site-dev`, `site-check` |
| CI | `contract.yml` unchanged; new `infra.yml`, `lab.yml`, `site.yml` with disjoint responsibilities |
| Versions | Python 3.12 (uv), Node 22.x (site `engines`, CI, Vercel) |
| Rounding | decimal-representation half-up (`1150 ms → 1.2 s`, `2650 ms → 2.7 s`), vectors in `contract/fixtures/format-vectors.json` win |
| Site | Astro static on `*.vercel.app`, Root Directory `site` + include files outside root, CLI always from repo root, no analytics, MIT `LICENSE`, author block from decisions.md in `site/src/site.config.ts` |

## 2. Infra (`.planning/infra/`)

### Top findings

1. **SILENT: `num_retries: 2` in LiteLLM `router_settings`.** A gateway retry is invisible to the lab, so measured latency and cost per call silently include retried attempts and the lab's own retry variants double-count. Fix: `num_retries: 0`, `timeout: 60`; the lab owns retries (lesson 1 "one retry" step and lesson 8 are explicit).
2. **BREAKS: wrong model ids and embedding size.** The plan used older model names and `text-embedding-3-small` at 1536 dims, and vector columns were `vector(1536)`. Every lab call would 404 or pgvector inserts would fail against bge-m3. Fix: aliases and prices exactly as decisions.md (table above, ids checked against `curl https://opencode.ai/zen/v1/models`); `vector(1024)` everywhere (spec, scenarios, todo).
3. **SILENT: `chat-large-backup` described as an automatic fallback.** An automatic fallback on a measured alias would report the backup's latency and cost under the primary's name. Fix: it is a manual remap target only; automatic fallback exists only on the lesson-8 demo aliases (`chat-resilient`, `demo-broken-primary`), which got prices so cost tracking does not show $0; the timeout demo uses the unroutable `http://192.0.2.1/v1`.
4. **BREAKS (risk to verify): `gpt-6-luna` and `muse-wonder-1.0` are Responses-API models on OpenCode.** LiteLLM reaches them through chat-completions translation; structured outputs and tool calls may not survive it. Fix: spike V8 rewritten to test every alias with plain chat, `response_format` JSON schema and a tool call, with the documented fallback path; failure blocks the affected roles before lab work.
5. **OPS: base URL, env and preflight drift.** The plan defaulted away from `zen/v1` and warned it was legacy (contradicting decisions.md); preflight missed port 3030; infra tests depended on an import path not set; there was no CI. Fix: `OPENCODE_BASE_URL=https://opencode.ai/zen/v1` with no warning; ports 3000/3030/4000/5433/8080/9090 checked; `infra-test` runs `uv run --no-project --python 3.12 --with pytest pytest -q -o pythonpath=infra infra/tests`; new `infra.yml` (`make infra-test` + `make infra-config` from a copied `.env.example`, no Docker daemon). `/model/info` returns `openai/<id>`: consumers must strip the provider prefix (documented, implemented in the lab).

Other changes: `.env` table gained `LANGFUSE_BASE_URL` and the lab section (`LAB_MAX_USD`, `LAB_TOTAL_MAX_USD`, `LAB_MAX_TOKENS`, `HF_TOKEN`); architecture diagram and sequence use `deepseek-v4.1-flash` with no gateway retries; §7 lists resolved questions 1–9.

## 3. Lab (`.planning/lab/`)

### Top findings

1. **BREAKS (budget): the US$5 total cap was unenforceable.** Only a per-run cap existed, with default `max_usd = 5.0`, so one run could spend the whole budget and nothing tracked spend across runs. Fix: `LAB_MAX_USD=0.50`, `LAB_TOTAL_MAX_USD=5.00`; pure `budget_decision(amount, run_spent, ledger_total, limits)`; `SpendLedger` port with `lab/spend.jsonl` (append-only, fsync, `lab/.cache/run.lock`, committed); `MeteredGateway` ledgers every paid call including doctor probes and warmups; `lab budget` command; `git.is_dirty` excludes `lab/spend.jsonl` so the ledger does not make the next run "dirty". OpenCode Console limit as a backstop (user action).
2. **BREAKS: Langfuse SDK pin incompatible with the server.** `langfuse` v3 against server v4 and the `LANGFUSE_HOST` name. Fix: `langfuse>=5,<6`, `LANGFUSE_BASE_URL`; `trace_url` is `null` for laptop runs (non-https `LANGFUSE_PUBLIC_URL`).
3. **SILENT: provenance and pricing keyed on `openai/<id>`.** `/model/info` returns the prefixed id, so price lookups fail or provenance shows the gateway-internal name. Fix: `domain/models.py upstream_id()` strips the prefix before pricing and `ModelRef`.
4. **BREAKS: lesson 8 blocked by its own invariants; lesson 1 over budget.** Rules E11/E12 (no gateway fallback/cache in measured variants) would reject lesson 8 entirely; `n=200` for lesson 1 exceeded the per-lesson cap once the safety factor applied. Fix: `Variant.gateway_features: frozenset[Literal["fallback","cache"]]` declares the exemption explicitly; lesson 1 `default_sample=100` (50 + 50 real BFCL questions), estimate ≈ $0.17 at current prices, ≈ $0.26 with the 1.5 safety factor. Estimates use current billed prices (`--list-prices` is informational; doctor warns when pricing is older than 30 days) because list prices × 1.5 would refuse even n = 100.
5. **OPS: Makefile, naming and contract API drift.** `lab-test` without a path collected contract and infra tests; helper `measured` collided with `lesson_contract.authoring`; embedder at 1536 dims; contract I/O did not use the real API. Fix: `lab-test: $(LAB) pytest -q -p no:cacheprovider lab/tests`; helpers renamed `measured_step` / `fmt_metric`; `GatewayEmbedder` 1024 dims; `contract_io` uses `validate_repository` and `canonical_json`; `DatasetRef.revision` recorded.

Other changes: one pass per sample with confidence intervals in `lab report`; ≤ 5 cassettes per variant; `doctor --probe`, `budget`, `estimate --list-prices`; `env/models.toml` roles (generator, generator_alt, generator_large, judge, embedder, reranker); scenarios updated (100 samples, ledger at $1.20 → $3.80 remaining, new scenario 5b refusing at $4.80); todo rewritten with spikes S1–S4; decisions 13–16 added.

## 4. Site (`.planning/site/`)

### Top findings

1. **SILENT: rounding contradicted decisions.md.** The plan followed the current contract code (half-up on the exact float, `1150 ms → 1.1 s`, `2650 ms → 2.6 s`). Decision: decimal-representation half-up. Fix: `metrics.ts` rounds in pure string arithmetic (`decimalOf` from `String(v)`, `shiftDecimal` for × 100 / ÷ 1000, `roundHalfUp`, `formatNumber(value, precision, shift)`), exact decimal subtraction for deltas (`0.12 → 0.015` = `−10.5 pp`), vectors win; scenario 6 and the fixture table now expect `1.2 s` / `2.7 s`. Depends on the contract switching its implementation and vectors (CR below).
2. **BREAKS: Vercel CLI deploy from `site/` ships no lessons.** The CLI uploads its working directory, so `../lessons` and `../contract` would be missing. Fix: every CLI command runs from the repo root; project settings Root Directory `site`, include files outside root, Node 22.x, Astro, Git connected; new scenario check that a CLI production deploy includes the ready lessons and that a missing `catalog.json` fails the build.
3. **BREAKS: fixture glob would ingest test vectors.** `contract/fixtures/*.json` matches `format-vectors.json` (and the coming Markdown vectors), which fail lesson parsing in preview builds. Fix: glob only `contract/fixtures/*.example.json`, with a test.
4. **OPS: env and canonical URL.** Astro/Vite does not read the root `.env` (and it holds lab secrets); `PUBLIC_SITE_URL` was required. Fix: optional vars in `site/.env.example`; origin = `PUBLIC_SITE_URL` → `https://${VERCEL_PROJECT_PRODUCTION_URL}` → localhost; repo URL, author and licence are constants in `site/src/site.config.ts`.
5. **OPS/decisions: analytics, licence, author, launch gate.** Plan had opt-in Vercel Analytics, no `LICENSE` owner, placeholder author and an open launch gate. Fix: analytics removed everywhere (spec, architecture, todo, launch; PageSpeed Insights only); site plan owns root `LICENSE` (MIT, © 2026 Fabrício Rosa); author block from decisions.md in footer and `/about`; launch gate = all 9 lessons ready with real numbers (production deploys before that are fine, the announcement waits); theme follows the system; `?step=` with `replaceState`.

Other changes: provenance card shows dataset revision and upstream model ids; home cards show `CatalogEntry.summary` when present; `.vercel/` ignored at the root; Makefile `site-dev` / `site-check` defined; `site.yml` stated independent of `contract.yml`; §8 CRs marked accepted, §9 resolved, decisions 11–14 added; todo lists the three contract dependencies.

## 5. Pre-flight checks still to run (in plan todos)

- Infra V8: every alias with chat, JSON-schema `response_format` and a tool call through LiteLLM (Responses-API translation for `gpt-6-luna`, `muse-wonder-1.0`).
- Re-capture prices before the first paid run (deepseek promo may end) and keep `model_info` = `pricing.toml`.
- Lab spikes S1–S4: what `response.model` and fallback/cache headers LiteLLM returns (feeds E11/E12); `langfuse_otel` nesting under the lab's `traceparent`; Langfuse SDK v5 API names; `/model/info` prefix shape for `upstream_id()`.
- Site: `vercel project inspect` after creation; preview deploy shows fixtures and `noindex`.

## 6. Contract change requests (for the contract agent)

1. **Pin the rounding algorithm.** Implement decimal-representation half-up with scaling as a decimal shift on the shortest repr (not float × 100 / ÷ 1000 before taking the repr). Add vectors that separate the two readings: `1150 ms → 1.2 s`, `2650 ms → 2.7 s`, `1.005 usd p2 → $1.01`, `0.145 percent p0 → 15%` and `p1 → 14.5%`, `1e-7 usd p6 → $0.000000`, and negative-zero handling for deltas.
2. **Update the prose that still says exact float:** contract spec §5.4 and decision 17 (`2650 → 2.6 s`).
3. **Markdown vectors file name:** `contract/fixtures/markdown-vectors.json` (`{ case, input, expected }`). Keep non-lesson fixtures without the `.example.json` suffix (the site loads only `*.example.json` as lessons).
4. **`CatalogEntry.summary: str | None`** in models, JSON Schema and `contract/ts/catalog.ts`.
5. **Optional:** warning-level `check` for straight links passing through a third entity (site CR3).

## 7. User-level questions

1. Set an OpenCode Console spend limit of about US$5 as a hard backstop to the lab ledger?
2. `chat-small-backup = muse-wonder-1.0` costs ~33× deepseek input (4.00 vs 0.12 per 1M). Acceptable for the backup role (used only in lesson 8 demos with small n)?
3. deepseek-v4.1-flash is on a 60% promo. If it ends mid-project, list prices (0.30 / 1.20) roughly 2.5× the lab cost; budgets still fit, but confirm re-running estimates is acceptable rather than switching models.
4. Vercel project name (determines the `*.vercel.app` URL used in canonicals and OG cards).
5. Docker Desktop memory ≥ 10 GiB for the full stack (already a listed user action).
