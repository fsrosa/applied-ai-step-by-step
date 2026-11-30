# Todo: Lab Framework

## Preparation
- [x] Grill the plan and reconcile with `.planning/decisions.md`, infra and site (`.planning/review-wave1.md`); `state: confirmed`.
- [x] Contract CR1–CR5 accepted and implemented in `contract/` (`spec.md` §10).
- [ ] Confirm the contract package is importable from `lab/` (`from lesson_contract import Lesson, Catalog, canonical_json, validate_repository, format_value`).
- [ ] Scaffold `lab/` (`pyproject.toml` with `requires-python ">=3.12,<3.13"`, `.python-version` 3.12, path dependency on `../contract`, `langfuse>=5,<6`, extras `retrieval`/`eval`, dev group); `uv sync --all-extras`.
- [ ] `lab/config/models.toml` (alias table exactly as `.planning/decisions.md`), `pricing.toml` (2026-11-30 OpenCode prices from `spec.md` §5.2, equal to `infra/litellm/config.yaml`), `lab.toml` (`max_usd=0.50`, `total_max_usd=5.00`); empty `lab/spend.jsonl`; root `.env.example` "Lab" section.

## Verification spikes (need the gateway; S1–S3 need the key, cost < $0.01, ledgered)
- [ ] S1. What LiteLLM returns in `response.model` for an alias (alias, `openai/<id>` or `<id>`), and which response header names carry attempted fallbacks / cache hits (shared with infra V5). Feeds E11/E12.
- [ ] S2. LiteLLM's `langfuse_otel` callback nests its generation under the lab's `traceparent` (shared with infra smoke `llm.trace_in_langfuse`). If not: `tracing.generations = "lab"` and disable the callback for lab traffic.
- [ ] S3. Langfuse Python SDK v5 API names used by the tracer: deterministic trace id from a seed, span/trace context to W3C `traceparent`, scores on a trace, `flush()`; reads `LANGFUSE_BASE_URL`.
- [ ] S4. `/model/info` shape: `litellm_params.model` carries the provider prefix; `upstream_id()` fixtures captured from the real response.

## Implementation Steps (Inside-Out)

### Phase 1: Derivers (Layer 1) + unit tests
- [ ] 1.1 `domain/types.py`, `domain/issues.py`.
- [ ] 1.2 `domain/stats.py` (percentile type 7, Wilson, seeded bootstrap).
- [ ] 1.3 `domain/cost.py` (cached and reasoning tokens, missing price issue).
- [ ] 1.4 `domain/retrieval_metrics.py`.
- [ ] 1.5 `domain/aggregate.py` + `domain/metric_defs.py` (standard aggregators, rounding).
- [ ] 1.6 `domain/sampling.py` (prefix property, stratified round-robin), `domain/scheduling.py`.
- [ ] 1.7 `domain/hashing.py` (config/request hash; sample count excluded).
- [ ] 1.8 `domain/budget.py` (estimate, projection, `ledger_total`, `budget_decision` with per-run, total and token caps).
- [ ] 1.9 `domain/models.py` (`upstream_id`), `domain/provenance.py` (placeholder rule, date/commit selection, `DatasetRef.revision`, notes).
- [ ] 1.10 `domain/verification.py` (E1–E12, with the `gateway_features` exemption), `domain/traces.py`, `domain/catalog_ops.py`.

### Phase 2: Orchestration (Layer 2) with fakes
- [ ] 2.1 `lesson_api.py`, `ports.py` (incl. `SpendLedger`).
- [ ] 2.2 `adapters/fake_gateway.py`, `adapters/result_store.py`, `adapters/spend_ledger.py` (needed to test the runner).
- [ ] 2.3 `orchestration/context.py` (metered gateway, role attribution, ledger append, hard stop on both caps, tool meter).
- [ ] 2.4 `orchestration/retry.py` (excluded time accounting).
- [ ] 2.5 `orchestration/runner.py` (run lock, resume, interleaving, concurrency, warmup, probes, health abort).
- [ ] 2.6 `orchestration/estimate.py` (current and list prices, ledger remaining).
- [ ] 2.7 `orchestration/export.py`, `adapters/contract_io.py` (`canonical_json`, `validate_repository`), `authoring.py` (`measured_step`, `fmt_metric`, `example`, `truncate_payload`).
- [ ] 2.8 `orchestration/publish.py`.
- [ ] 2.9 `tests/toy_lesson/` + integration tests for scenarios 4, 5, 5b, 6, 8, 9, 10, 11, 12 in fake mode.

### Phase 3: Adapters (Layer 3)
- [ ] 3.1 `adapters/settings.py` (env + TOML; refuses `LAB_MAX_USD > LAB_TOTAL_MAX_USD`).
- [ ] 3.2 `adapters/litellm_gateway.py` (streaming, TTFT, usage, `/model/info`, cost header) + `respx` SSE tests.
- [ ] 3.3 `adapters/replay_gateway.py` (record/replay, miss error, ≤ 5 samples per variant) + round-trip test.
- [ ] 3.4 `adapters/langchain_model.py` (`GatewayChatModel`: `bind_tools`, `with_structured_output`; tool-metering callback) + tests with the fake gateway, including a LangGraph two-node graph.
- [ ] 3.5 `adapters/embeddings.py` (1024-dim assertion), `adapters/rerank.py` (gateway, direct TEI fallback, fakes).
- [ ] 3.6 `adapters/memory_store.py`, `adapters/bm25_index.py`, `adapters/pgvector_store.py` (+ `pg`-marked test with `vector(1024)`).
- [ ] 3.7 `adapters/langfuse_tracer.py` (SDK v5 per S3; deterministic trace ids, spans, scores, no-op fallback).
- [ ] 3.8 `adapters/hf_dataset.py` + `orchestration/datasets.py` (gated refusal, license check, lock file, checksums).
- [ ] 3.9 `adapters/git.py` (dirty check excludes `lab/spend.jsonl`); `orchestration/doctor.py` (alias/upstream match, pricing coverage and age, paid probes only with `--probe`).

### Phase 4: Entrypoints (Layer 4)
- [ ] 4.1 `cli.py` (Typer): list, doctor, datasets, estimate, run, report, export, publish/unpublish, cache, budget; exit codes.
- [ ] 4.2 `lessons/__init__.py` registry + registry/catalog consistency test.
- [ ] 4.3 `Makefile` targets `lab-test` (explicit `lab/tests` path), `lab-check`, `lab-budget`; `.github/workflows/lab.yml` (Python 3.12 via `astral-sh/setup-uv`, sockets disabled, no secrets).
- [ ] 4.4 `lab/README.md` (offline vs live, budget and ledger, adding a lesson: copy lesson 1's layout); root `README.md` paragraph.

### Phase 5: Lesson 1 skeleton (proves the extension points; content planned separately)
- [ ] 5.1 `lessons/structured_outputs_tool_calling/dataset.py`: BFCL loader at the pinned revision, type and name normalisation; lock entry; tiny attributed fixture subset.
- [ ] 5.2 One variant (`prompt_only`) + scoring stub wired end to end in fake mode; the rest belongs to the lesson 1 plan.

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify every scenario in `scenarios.md` (fake/replay mode now; live parts once the key exists).
- [ ] After the key exists: spikes S1–S4, `lab doctor --probe`, live smoke run (`--sample 10`), traces in Langfuse, `lab budget` shows the spend.
- [ ] Promote `architecture.md` to `docs/architecture/lab/lab-framework.md`.
- [ ] Run `/review-wap`.

## Resolved Questions (`.planning/decisions.md`)
- Models: alias table in `.planning/decisions.md`; `doctor --probe` measures capabilities of `deepseek-v4.1-flash`, `muse-wonder-1.0`, `kimi-k3.1-pro`, `gpt-6-luna` through the chat-completions translation (infra spike V8).
- Variance: one pass per sample plus CIs. Cassettes: ≤ 5 samples per variant. CLI: Typer.
- Ragas for RAG metrics (lessons 2, 9); DeepEval allowed in lesson 4; decided per lesson plan.
- Lesson 1 uses real BFCL questions; no flight analogy.
- Public Langfuse: none yet; the lab runs on the laptop, `trace_url` stays `null`. If a VPS Langfuse arrives, lessons are re-run against it (deterministic trace ids keep URLs stable per instance).
- Embeddings `bge-m3` (1024 d) and rerank TEI `BAAI/bge-reranker-base`, both via the gateway.
