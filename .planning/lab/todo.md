# Todo: Lab Framework

## Preparation
- [ ] Run `/grill-plan-wap` on this plan; resolve open questions (below) and set `spec.md` to `state: confirmed`.
- [ ] Confirm the contract package is importable (`from lesson_contract import Lesson, …, canonical_json`) and check the shape of `lesson_contract.authoring`; file CR1–CR5 (`spec.md` §10) with the contract owner.
- [ ] Align with the infra plan: alias names, `/model/info` access with the lab key, embeddings/rerank serving, gateway-side Langfuse logging off for lab traffic.
- [ ] Scaffold `lab/` (`pyproject.toml`, `.python-version` 3.12, path dependency on `../contract`, extras `retrieval`/`eval`, dev group); `uv sync --all-extras`.
- [ ] `lab/config/{models,pricing,lab}.toml` with placeholder upstream ids and zero prices clearly marked; `.env.example` additions.

## Implementation Steps (Inside-Out)

### Phase 1: Derivers (Layer 1) + unit tests
- [ ] 1.1 `domain/types.py`, `domain/issues.py`.
- [ ] 1.2 `domain/stats.py` (percentile type 7, Wilson, seeded bootstrap).
- [ ] 1.3 `domain/cost.py` (cached and reasoning tokens, missing price issue).
- [ ] 1.4 `domain/retrieval_metrics.py`.
- [ ] 1.5 `domain/aggregate.py` + `domain/metric_defs.py` (standard aggregators, rounding).
- [ ] 1.6 `domain/sampling.py` (prefix property, stratified round-robin), `domain/scheduling.py`.
- [ ] 1.7 `domain/hashing.py` (config/request hash; sample count excluded).
- [ ] 1.8 `domain/budget.py` (estimate, projection, decision).
- [ ] 1.9 `domain/provenance.py` (placeholder rule, date/commit selection, notes).
- [ ] 1.10 `domain/verification.py` (E1–E12), `domain/traces.py`, `domain/catalog_ops.py`.

### Phase 2: Orchestration (Layer 2) with fakes
- [ ] 2.1 `lesson_api.py`, `ports.py`.
- [ ] 2.2 `adapters/fake_gateway.py`, `adapters/result_store.py` (needed to test the runner).
- [ ] 2.3 `orchestration/context.py` (metered gateway, role attribution, hard spend stop, tool meter).
- [ ] 2.4 `orchestration/retry.py` (excluded time accounting).
- [ ] 2.5 `orchestration/runner.py` (resume, interleaving, concurrency, warmup, probes, health abort).
- [ ] 2.6 `orchestration/estimate.py`.
- [ ] 2.7 `orchestration/export.py`, `adapters/contract_io.py`, `authoring.py`.
- [ ] 2.8 `orchestration/publish.py`.
- [ ] 2.9 `tests/toy_lesson/` + integration tests for scenarios 4, 5, 6, 8, 9, 10, 11, 12 in fake mode.

### Phase 3: Adapters (Layer 3)
- [ ] 3.1 `adapters/settings.py` (env + TOML).
- [ ] 3.2 `adapters/litellm_gateway.py` (streaming, TTFT, usage, `/model/info`, cost header) + `respx` SSE tests.
- [ ] 3.3 `adapters/replay_gateway.py` (record/replay, miss error) + round-trip test.
- [ ] 3.4 `adapters/langchain_model.py` (`GatewayChatModel`: `bind_tools`, `with_structured_output`; tool-metering callback) + tests with the fake gateway, including a LangGraph two-node graph.
- [ ] 3.5 `adapters/embeddings.py`, `adapters/rerank.py` (gateway, direct TEI fallback, fakes).
- [ ] 3.6 `adapters/memory_store.py`, `adapters/bm25_index.py`, `adapters/pgvector_store.py` (+ `pg`-marked test).
- [ ] 3.7 `adapters/langfuse_tracer.py` (deterministic trace ids, generations with usage/cost/completion start time, scores, no-op fallback).
- [ ] 3.8 `adapters/hf_dataset.py` + `orchestration/datasets.py` (gated refusal, license check, lock file, checksums).
- [ ] 3.9 `adapters/git.py`; `orchestration/doctor.py` (capability probes).

### Phase 4: Entrypoints (Layer 4)
- [ ] 4.1 `cli.py` (Typer): list, doctor, datasets, estimate, run, report, export, publish/unpublish, cache; exit codes.
- [ ] 4.2 `lessons/__init__.py` registry + registry/catalog consistency test.
- [ ] 4.3 `Makefile` targets `lab-test`, `lab-check`; `.github/workflows/lab.yml` (sockets disabled, no secrets).
- [ ] 4.4 `lab/README.md` (offline vs live, adding a lesson: copy lesson 1's layout); root `README.md` paragraph.

### Phase 5: Lesson 1 skeleton (proves the extension points; content planned separately)
- [ ] 5.1 `lessons/structured_outputs_tool_calling/dataset.py`: BFCL loader at the pinned revision, type and name normalisation; lock entry; tiny attributed fixture subset.
- [ ] 5.2 One variant (`prompt_only`) + scoring stub wired end to end in fake mode; the rest belongs to the lesson 1 plan.

## Verification & Polish
- [ ] `make lab-check` and `make contract-check` green.
- [ ] Verify every scenario in `scenarios.md` (fake/replay mode now; live parts once the key exists).
- [ ] After the key exists: `lab doctor`, live smoke run (`--sample 10`), check traces in Langfuse, fill `pricing.toml` with sourced prices.
- [ ] Promote `architecture.md` to `docs/architecture/lab/lab-framework.md`.
- [ ] Run `/review-wap`.

## Open Questions (resolve before `confirmed`)
1. Does LiteLLM return the alias or the upstream id in `response.model`? The infra plan says the lab reads `/model/info` with the master key, so the alias → upstream map is settled. `response.model` is only needed for the per-call fallback check (E11).
2. Does LiteLLM's Langfuse callback (OTel) honour the lab's `traceparent` so its generations nest under lab spans? Infra smoke check V6 relies on the same mechanism. If it doesn't, switch to `tracing.generations = "lab"` and ask infra to disable the callback for lab traffic.
3. Embeddings and rerank: settled by the infra plan (gateway `embed` → `text-embedding-3-small`, `rerank` → TEI behind LiteLLM, direct TEI fallback). Keep only if infra changes.
4. Public Langfuse: will traces be on the instance that ran them (deterministic trace ids make URLs stable), or replayed into a public one later?
5. Infra proposes `chat-small=gpt-6-luna`, `chat-large=claude-sonnet-5-5`, `judge=gpt-6.2-sol`. Non-OpenAI models go through OpenCode's chat-completions translation, so do they support strict JSON schema, streamed tool calls, seed and usage in streams? `lab doctor` probes this; lesson 1's `strict_schema` variant depends on it.
6. Repeated measurements (R > 1 runs per sample) for variance, or single pass + CIs only?
7. Size limit for committed cassettes per lesson (proposal: at most 5 samples per variant).
8. Typer vs argparse (the contract CLI uses argparse).
9. Ragas vs DeepEval for faithfulness/judge metrics: deferred to the lesson 2/4 plans; the framework only guarantees the judge model goes through the metered gateway.
10. Lesson 1 narrative: real BFCL questions in scenes, or the flight-search framing as an explicit analogy?
