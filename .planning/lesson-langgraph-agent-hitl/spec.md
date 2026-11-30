---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Lesson `langgraph-agent-hitl` — LangGraph agent with human-in-the-loop

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins on conflict), `.planning/lesson-contract/spec.md` (confirmed), `.planning/lab/spec.md` (lesson module API), `.planning/infra/spec.md`, `.planning/lab-extensions/spec.md` (EXT ids), `.planning/infra-extensions/spec.md` (INF ids). Narrative and scenes: `narrative.md`. Observable behaviour: `scenarios.md`.

## 1. Summary & Goals

A single customer-support agent with 15 tools works on a mock retail store. Seven tools change data (cancel, modify, return, exchange). The lesson measures what it takes to leave such an agent running:

1. **Problem:** a plain tool loop executes wrong writes and has no answer to a crash mid-task.
2. **Technique:** explicit LangGraph state, a Postgres checkpointer with resume, idempotent write tools, an `interrupt()` approval gate before every write, and a step budget plus error cap that end in a handoff.
3. **Tradeoff:** a tighter step budget saves money and sends more tasks to people.

Every number is measured by the lab on a small, honest sample (12 tasks per variant, see §3.4). No LLM judge is needed: scoring is deterministic against the dataset's expected store state.

Catalog entry: id `langgraph-agent-hitl`, title **"LangGraph agent with human-in-the-loop"** (must equal `lessons/catalog.json`, rule C3), level `advanced`, ~14 minutes.

## 2. Problem statement (reader-facing)

A support agent that can cancel orders and issue refunds is useful exactly because it acts. The same property makes three failure modes expensive: (a) the model picks a plausible but wrong write and executes it; (b) the process dies after a side effect and a naive restart redoes or contradicts it; (c) a confused agent loops until a recursion limit throws. The lesson shows each failure with measured numbers, then the LangGraph mechanism that addresses it, then what that mechanism costs.

## 3. Dataset & task source

### 3.1 Source (verified 2026-11-30)

| Field | Value |
|---|---|
| Name | τ-bench (tau-bench), retail domain |
| URL | https://github.com/sierra-research/tau-bench |
| License | **MIT** (GitHub license API: `spdx_id: MIT`) |
| Revision pin | commit `59a200c6d575d595120f1cb70fea53cef0632f6b` (2026-03-18, `main`) |
| Fetch | `HttpFiles` at raw URLs pinned to the commit (`https://raw.githubusercontent.com/sierra-research/tau-bench/59a200c6d575d595120f1cb70fea53cef0632f6b/<path>`), sha256 locked by `lab datasets lock`. The SPDX id is recorded by hand from the GitHub license API (LCR-10 rejected, lab-extensions §2.1). Pre-flight: the data files are not Git LFS pointers. |
| Files used | `tau_bench/envs/retail/data/{users,orders,products}.json` (≈ 2.3 MB total), `tau_bench/envs/retail/tasks_test.py` (115 tasks), `tau_bench/envs/retail/wiki.md` (agent policy, 5.7 KB), `tau_bench/envs/retail/tools/*.py` (16 tools, reference logic for the port) |
| Redistributable | yes (MIT, with copyright notice): tiny fixtures may be committed with `ATTRIBUTION.md` |
| Data nature | synthetic store data and tasks created by the benchmark authors; no real personal data |

`DatasetInfo(name="τ-bench retail (test tasks)", url="https://github.com/sierra-research/tau-bench", license="MIT", revision="59a200c6d575d595120f1cb70fea53cef0632f6b", subset="retail test tasks with ≥1 write action, single-shot adaptation", redistributable=True)`.

### 3.2 Parsing (pure, no code execution)

`tasks_test.py` is Python source. It is **never imported or executed**. `dataset.py` parses it with `ast.parse` and a whitelist walker that accepts only `Task(...)`, `Action(...)`, keyword arguments, string/number/bool/None constants, lists and dicts; anything else raises `UnsupportedTaskSyntax`. Each task becomes `RetailTask(id="retail-test-NNN" (index in TASKS_TEST at the pinned revision), user_id, instruction, actions: list[Action], outputs: list[str])`.

### 3.3 Single-shot adaptation (stated in the lesson)

τ-bench normally pairs the agent with an LLM user simulator over several turns. That doubles the LLM bill and adds a second source of variance. This lesson runs **single-shot**:
- The user message is the task instruction verbatim, wrapped as: `Customer brief (the customer will not reply; treat this as their complete request):\n<instruction>`.
- The system prompt is `wiki.md` verbatim plus a fixed lab addendum: no follow-up questions are possible; finish with a reply to the customer; consequential actions are confirmed by the approval system when one exists (otherwise act directly).
- Numbers are **not comparable** to the τ-bench leaderboard. The methodology note in `provenance.notes` says so.

### 3.4 Sample

- Eligible: test tasks with ≥ 1 write action among the 7 write tools and no `transfer_to_human_agents` in the expected actions (crash injection needs a write; a transfer task has no store-state target).
- Stratum = family of the first expected write: `cancel`, `modify_order` (address, items, payment), `modify_user`, `return`, `exchange`. `stratify=True`, seeded round-robin (lab `sampling.select_sample`).
- **`default_sample = 12`** per variant (decisions: 12 tasks are fine), the same 12 tasks for every variant (prefix property). Agent tasks cost ~8–10 LLM calls each, and the per-lesson cap is US$0.50, so this sample is small on purpose. The lesson says so in the recap. At n=12 a 95% Wilson interval on a rate is about ±25 points. Prose treats rate differences inside the intervals as noise (computed, §6).
- n is confirmed after a 2-task probe (§7.3).

## 4. Variants and aliases

All variants use role `generator` → alias **`chat-small`** (`deepseek-v4.1-flash`, decisions.md). `chat-large` is **not** used: the task is tool selection over a 15-tool, 1.4k-token policy, which the small model handles, and Kimi K3.1 Pro at $2/$10 per M would consume the budget on one variant. `temperature=0`, `max_tokens=512` per call, `parallel_tool_calls=False` (one tool call per turn keeps the approval routing exact), reasoning off per deployment (INF-1, EXT-1), fresh deep copy of the store per task.

The graph is the same explicit `StateGraph` in every variant (`agent` → conditional route → `read_tools` | `write_tools` | `approval` | `give_up` | END). Variants only toggle options, so step deltas are attributable.

| Step id | Variant id | `version` | Options | Notes |
|---|---|---|---|---|
| `no-brakes` | `graph_baseline` | 1 | no checkpointer, no approval, recursion limit 50, writes direct | Baseline. |
| `crash-mid-task` | `crash_restart` | 1 | baseline + `CrashAfterFirstWrite`; on crash, rerun from scratch on a new thread **with the already-mutated store** | Shows the waste and the "world moved" hazard. |
| `checkpoint-resume` | `crash_resume` | 1 | + `AsyncPostgresSaver`; on crash, `ainvoke(None, same thread)`; write tools idempotent by key = `tool_call_id` | Idempotency is in every variant's tools; only resume makes it fire. |
| `approve-writes` | `hitl_approval` | 1 | + approval node with `interrupt()` before writes; scripted reviewer; checkpointer on; no crash | |
| `step-budget` | `hitl_budget` | 1 | + `MAX_TURNS=12`, `MAX_TOOL_ERRORS=3` (consecutive) → `give_up` node → `transfer_to_human_agents(summary)` | |
| `tight-budget` | `hitl_budget_tight` | 1 | `MAX_TURNS=6` | Tradeoff. |
| `recap` | reuses `hitl_budget` | — | | |

### 4.1 Crash injection (deterministic)

`CrashAfterFirstWrite` wraps the write-tool node. After the first write tool **commits** its effect and before the node returns (so LangGraph has not written the checkpoint for that super-step), it raises `SimulatedCrash`. That is the worst point to crash: a naive restart redoes the write against a changed store, and a resume re-runs the tool step. One crash per task at most. Tasks where the agent never writes do not crash; `crashed` is recorded per sample, and the crash rate is a diagnostic shown in prose.

### 4.2 Scripted reviewer (reproducible human-in-the-loop)

`reviewer.decide(pending, task) -> Decision(approved: bool, reason: str)` is a **pure** function. It approves a proposed write iff some expected write action of the task has the same tool name and equal normalized arguments: string ids are compared case-sensitively, lists are compared as multisets, and `payment_method_id` is compared exactly. Rejection reason (fixed text): `"Not approved: this is not what the customer asked for."`

Honesty statement for the lesson (decisions: a scripted reviewer is acceptable when the prose discloses it): the reviewer plays the customer, who knows what they asked for. In τ-bench that role is also played by an instruction-aware user simulator. This makes it an **upper bound** on a real reviewer, and it makes `wrong_write_rate` 0 **by construction** for gated variants. What the step measures is how often the agent needed correcting (`interventions_per_task`) and whether it recovered (`success_rate`). Human wait time is not simulated; latency excludes it, and the metric description says so.

### 4.3 Step budget and error cap

State carries `turns` (incremented per agent node run) and `tool_errors` (consecutive tool results starting with `Error:`, reset on success). The route function sends the run to `give_up` when either cap is reached. `give_up` builds a deterministic summary (last user-facing facts: authenticated user id, order ids touched, pending intent; no LLM call) and calls `transfer_to_human_agents`. `GraphRecursionError` (only reachable in variants without a budget) is caught by the variant and recorded as `budget_stop=True`, `stop_reason="recursion_limit"`. It is a lesson-semantic outcome, not a crash (lab contract §4.1: failures are returned, not raised).

## 5. Metrics

Declared order = chip order. All aggregated over `ok` samples (lab §5.3). `n` = 12.

| id | label | format | precision | unit | better | description (tooltip) |
|---|---|---|---|---|---|---|
| `success_rate` | Tasks solved | percent | 0 | null | up | Share of tasks whose final store state equals τ-bench's expected state and whose reply contains every required output (τ-bench reward, single-shot runs). |
| `wrong_write_rate` | Wrong writes | percent | 0 | null | down | Share of tasks where at least one executed write matches no expected write (tool name and normalized arguments). |
| `interventions_per_task` | Reviewer rejections | decimal | 2 | per task | down | Mean writes rejected by the scripted reviewer per task. Empty where no approval gate exists. |
| `tool_calls_per_task` | Tool calls / task | decimal | 1 | calls | down | Mean tool calls the model requested per task, including rejected, failed and post-crash repeated calls. |
| `tokens_per_request` | Tokens / task | integer | 0 | tokens | down | Mean prompt + completion tokens over all LLM calls of a task, crashed attempts included. |
| `latency_p50_ms` | Latency p50 | duration_ms | 0 | null | down | Median wall time per task including crash recovery. The scripted reviewer answers instantly; human wait time is excluded. |
| `cost_per_1k_usd` | Cost / 1k tasks | usd | 2 | null | down | Mean model cost of 1,000 tasks at OpenCode Go list prices, cached-prompt discount included. |
| `limit_stop_rate` | Budget stops | percent | 0 | null | down | Share of tasks ended by the step budget or error cap (by the recursion limit of 50 where no budget exists). |

### 5.1 Per-sample scores (`scoring.py`, pure)

`score(task, output) -> Scores`:
- `solved: bool`: τ-bench reward port. (1) Replay the task's expected actions on a fresh store copy with the same tool implementations and hash both stores with τ-bench's method (sha256 of canonical sorted JSON of the whole store). (2) Every string in `task.outputs` appears in the final assistant reply after lowercasing and removing commas. `solved = hashes_equal and outputs_ok`.
- `wrong_write: bool`: any **successfully executed** write (tool returned without `Error:`) not matched by an expected write under the reviewer's normalization (§4.2). Idempotent replays count once.
- `interventions: float | None`: rejections count; `None` when the variant has no gate.
- `tool_calls: float`: tool calls requested by the model (all attempts).
- `budget_stop: bool`; `stop_reason: "final" | "budget" | "error_cap" | "recursion_limit"` (diagnostic).
- Diagnostics (scores not shown as chips): `crashed: bool`, `dedup_hits: float`, `tool_errors: float`, `checkpoint_ms_mean: float | None`.

Aggregators (`metrics.py`): `rate("solved")`, `rate("wrong_write")`, `mean_score("interventions")` (all `None` → `None`), `mean_score("tool_calls")`, `tokens_per_request(roles=("generator",))`, `latency_p(50)`, `cost_per_1k(roles=("generator",))`, `rate("budget_stop")`. `MetricDef`s from `lab.domain.metric_defs` factories with the labels and descriptions above (`tokens_per_request(label="Tokens / task")`: one lab sample is one task, so the canonical id is kept).

### 5.2 Null policy per step

| Step | interventions | everything else |
|---|---|---|
| `no-brakes`, `crash-mid-task`, `checkpoint-resume` | `null` (no gate) | measured |
| `approve-writes`, `step-budget`, `tight-budget`, `recap` | measured | measured |

### 5.3 Expected movement (hypotheses, not claims)

| Step | Hypothesis |
|---|---|
| `no-brakes` | success 30–55%, wrong writes 10–35%, 7–11 tool calls, 40–70k tokens/task |
| `crash-mid-task` | tokens +30–70% vs baseline, success ≤ baseline (store already mutated), latency up |
| `checkpoint-resume` | tokens within ~10% of baseline, success ≈ baseline, `dedup_hits` > 0 on crashed tasks |
| `approve-writes` | wrong writes 0 (by construction), rejections 0.2–0.8/task, success ≥ baseline, tokens +5–20% |
| `step-budget` | budget stops 0–15%, p95 tool calls bounded, success ≈ previous |
| `tight-budget` | budget stops 30–70%, cost down 20–40%, success down |

## 6. Claims (export fails if any does not hold, lab E6)

| # | Claim | `holds(results)` |
|---|---|---|
| C1 | Restarting after a crash costs more tokens than the uninterrupted run | `tokens_per_request(crash_restart) > tokens_per_request(graph_baseline)` |
| C2 | Resuming from a checkpoint costs fewer tokens than restarting | `tokens_per_request(crash_resume) < tokens_per_request(crash_restart)` |
| C3 | The crash actually happened in most resumed tasks | `diag(crash_resume).crash_rate >= 0.5` |
| C4 | Idempotency keys absorbed at least one replayed write | `sum dedup_hits(crash_resume) >= 1` |
| C5 | The approval gate leaves no wrong write executed | `wrong_write_rate(hitl_approval) == 0 and wrong_write_rate(hitl_budget) == 0` |
| C6 | The agent needed correcting at least once (the gate did work) | `interventions_per_task(hitl_approval) > 0` |
| C7 | The step budget bounds tool calls | `diag(hitl_budget).max_tool_calls <= 12` (one model-requested call per turn with `parallel_tool_calls=False`; the transfer issued by `give_up` is not model-requested) |
| C8 | A tighter budget is cheaper and stops more tasks | `cost(hitl_budget_tight) < cost(hitl_budget) and limit_stop_rate(tight) >= limit_stop_rate(budget)` |

Narrative wording about success differences is **computed, not claimed**. `narrative.py` calls `lab.authoring.differs(results, "success_rate", a, b)` (EXT-19), which compares the Wilson intervals in `diagnostics.intervals`. It writes "changes from X to Y" only when the intervals do not overlap. Otherwise it writes "X versus Y, inside the noise at n=12".

## 7. Cost estimate

### 7.1 Prices (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models`, captured 2026-11-30, `pricing.toml` version `2026-11-30-go`, USD per 1M tokens)

| Model (alias) | Input | Cached read | Output |
|---|---|---|---|
| `deepseek-v4.1-flash` (`chat-small`) | $0.15 | $0.003 | $0.60 |

Costs are at Go list prices (decisions: "Cost metric"). Runs avoid Go's 2× windows (weekdays 01–04 and 06–10 UTC). Every call of one task carries the same `x-opencode-session` (EXT-24), so the conversation is one Go session; whether Go's prefix cache depends on it is checked by the probe's `cached_prompt_share`.

### 7.2 Per-task model (assumptions, to be replaced by the probe)

Per uninterrupted task: ~9 LLM calls, mean prompt ~6.5k tokens (policy + 15 tool schemas ≈ 3.6k-token stable prefix + growing history), ~120 completion tokens per call. That gives ≈ 58.5k input and 1.1k output tokens per task. Provider prefix caching should serve ~80% of input as cached reads, because each call's prompt is the previous call's prompt plus new messages.

| Per task | Cached 80% | No caching |
|---|---|---|
| Cost | $0.0026 | $0.0094 |

Variant multipliers vs baseline: restart 1.5, resume 1.05, approval 1.15, budget 1.0, tight 0.7, baseline 1.0. Sum 6.4. Total = 6.4 × 12 = 76.8 task-equivalents.

| Lesson total (12 tasks × 6 variants) | Cached 80% | No cache |
|---|---|---|
| USD | **$0.20** | $0.73 |

Plus warmup (2 calls) and the probe (2 tasks), under $0.02.

**Guard arithmetic (wave 2 review).**
- The pre-run guard prices `estimate_fn` output with the 1.5 safety factor. With today's uncached-only `CallEstimate`, the estimate is $0.73 × 1.5 = $1.09, so the guard would refuse n = 12. With EXT-10 (`CallEstimate.cached_prompt_tokens`, capped at the probe's measured `cached_prompt_share`), the estimate is ≈ $0.20 × 1.5 = $0.30. EXT-10 is therefore blocking.
- Token cap: 76.8 task-equivalents × ≈ 59.6k tokens ≈ 4.6M tokens, × 1.5 ≈ 6.9M, above the per-run `max_tokens = 5,000,000` (`lab/config/lab.toml`). The full run sets `LAB_MAX_TOKENS=8000000` (an existing env override). The dollar caps still apply.

### 7.3 Budget gate (mandatory procedure)

1. `lab run langgraph-agent-hitl --variant graph_baseline --sample 2 --max-usd 0.05`. This measures the real cost per task and `diagnostics.cached_prompt_share`.
2. Choose n = min(12, floor(0.40 / (6.4 × measured cost per task))). If n < 8, drop `hitl_budget_tight`; the tradeoff step then becomes prose on `hitl_budget` diagnostics and narrative.md step 6 is removed (6 steps remain valid). Record the decision in `provenance.notes`.
3. Full run: `LAB_MAX_TOKENS=8000000 lab run langgraph-agent-hitl --max-usd 0.50`. The lab's live projection aborts before overspend, and the run is resumable.

## 8. Resources

| Resource | Choice | Notes |
|---|---|---|
| Tools | 15 Python ports of τ-bench retail tools (`think` dropped): read = `calculate`, `find_user_id_by_email`, `find_user_id_by_name_zip`, `get_order_details`, `get_product_details`, `get_user_details`, `list_all_product_types`; write = `cancel_pending_order`, `exchange_delivered_order_items`, `modify_pending_order_address`, `modify_pending_order_items`, `modify_pending_order_payment`, `modify_user_address`, `return_delivered_order_items`; terminal = `transfer_to_human_agents` | Pure functions over a `RetailStore` dataclass; same error strings as upstream (`"Error: ..."`); MIT notice in the module header. Each write takes a keyword-only `idempotency_key` injected by the tool node from `tool_call_id` (hidden from the model schema). |
| LangGraph | `langgraph` 1.2.x, `StateGraph`, `interrupt`, `Command` | Model via `ctx.chat_model("generator")` (lab `GatewayChatModel`: metered, traced, replayable). |
| Checkpointer | **Postgres**: `langgraph-checkpoint-postgres` 3.2.x `AsyncPostgresSaver` on the lab Postgres (`pctx.postgres_url`, EXT-8, i.e. `PGVECTOR_URL`, port 5433), opened once per run in `lifespan` (EXT-7); schema `lg_hitl` via `options=-c search_path=lg_hitl`; `setup()` idempotent | Thread id = `f"{config_hash}:{sample_id}:{attempt}"`. Tests use `InMemorySaver` (or `langgraph-checkpoint-sqlite` for a crash/resume test that reopens the saver). Checkpoint tables are dropped by `lab cache prune --lesson langgraph-agent-hitl`. |
| Human | scripted reviewer (§4.2) | Pure; unit-tested on real tasks. |
| MCP | none in this lesson | MCP is lesson 7's subject. |
| Infra changes | INF-1 only (reasoning off) | Uses existing `chat-small` and lab Postgres. |

## 9. Layered Architecture Plan (Inside-Out)

Package: `lab/src/lab/lessons/langgraph_agent_hitl/` (abbrev. `P/`).

- **Layer 1: Derivers (pure)**
  - `P/dataset.py`: `parse_tasks(source: str) -> list[RetailTask]` (AST whitelist), `task_stratum(task) -> str`, `eligible(task) -> bool`, `wrap_brief(instruction) -> str`.
  - `P/store.py`: `RetailStore` (frozen-on-load JSON, mutable working copy), `store_hash(store) -> str` (τ-bench canonical hash).
  - `P/retail_tools.py`: the 15 tool functions `(store, **args) -> str`, `WRITE_TOOLS`, `READ_TOOLS`, `tool_schemas() -> list[dict]` (OpenAI tool JSON, idempotency key hidden).
  - `P/reviewer.py`: `normalize_args(name, args)`, `decide(pending, task) -> Decision`.
  - `P/budget.py`: `route(state, options) -> str`, `summarize_progress(messages) -> str`.
  - `P/scoring.py`: `expected_store_hash(task, base_store)`, `score(task, output) -> Scores`.
  - `P/metrics.py`: `METRICS: list[MetricSpec]`.
  - `P/scenes.py` + `P/narrative.py`: `build_lesson(results) -> Lesson`, `CLAIMS`, `differs(...)`.
- **Layer 2: Orchestration**
  - `P/graph.py`: `build_graph(options: GraphOptions, tools_runtime) -> StateGraph`; nodes `agent`, `read_tools`, `write_tools`, `approval`, `give_up`.
  - `P/variants.py`: six `Variant`s; each `run(task, ctx, resources)` creates the store copy, compiles the graph with or without the checkpointer, drives interrupts with the reviewer, handles `SimulatedCrash` (restart or resume), and returns `HitlOutput(final_reply, executed_writes, tool_calls, interventions, stop_reason, crashed, dedup_hits, store_hash, tool_errors)`.
  - `P/__init__.py`: `LESSON = LessonModule(id="langgraph-agent-hitl", roles={"generator"}, dataset=SOURCE, default_sample=12, sample_seed=606, stratify=True, variants=[...], score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, lifespan=lifespan)`. Each variant's `estimate_fn` declares `cached_prompt_tokens` (EXT-10).
- **Layer 3: Adapters**
  - `P/crash.py`: `CrashAfterFirstWrite` (wraps the write node, raises `SimulatedCrash`).
  - `P/resources.py`:
    - `prepare(pctx, samples)` loads the store JSON and `wiki.md` through `pctx.files` (EXT-8), independent of the selection.
    - `lifespan(pctx, prepared)` (EXT-7) opens the `AsyncPostgresSaver` pool for the run and closes it on exit. When `pctx.postgres_url is None` (fake and replay), it uses `InMemorySaver`.
    - The dataset source is `HttpFiles` with raw URLs pinned to the commit.
- **Layer 4: Entrypoints**
  - Registration in `lab/src/lab/lessons/__init__.py` (`REGISTRY`). No new CLI.

## 10. Files Impacted

- **Create:** `lab/src/lab/lessons/langgraph_agent_hitl/{__init__,dataset,store,retail_tools,reviewer,budget,graph,crash,resources,variants,scoring,metrics,scenes,narrative}.py`; `lab/tests/lessons/langgraph_agent_hitl/{test_dataset,test_retail_tools,test_reviewer,test_budget,test_scoring,test_graph_offline,test_crash_resume,test_build_lesson}.py`; `lab/tests/fixtures/datasets/langgraph-agent-hitl/` (3 tasks + a store subset sufficient for them, `ATTRIBUTION.md`); `lab/tests/fixtures/results/langgraph-agent-hitl/*.jsonl`; `lab/tests/fixtures/cassettes/langgraph-agent-hitl/` (≤ 5 samples per variant, decisions.md).
- **Modify:** `lab/src/lab/lessons/__init__.py` (register); `lab/datasets.lock.toml` (pin + sha256 via `lab datasets lock`); (extra `agents` comes from EXT-21); `lab/config/models.toml` (no change: role `generator` → `chat-small`).
- **Generated by the lab:** `lessons/langgraph-agent-hitl.json`; catalog status via `lab publish`.

## 11. Testing & Verification Strategy

- **Unit (Layer 1, business language):** `test_task_file_is_parsed_without_executing_code` (real pinned `tasks_test.py` → 115 tasks; injected `import os` node → `UnsupportedTaskSyntax`); `test_replaying_expected_actions_changes_the_store_hash` and `test_a_wrong_exchange_does_not_reproduce_the_expected_hash` (real task 0); `test_reviewer_approves_the_expected_exchange_and_rejects_a_different_item`; `test_reviewer_compares_item_lists_as_multisets`; `test_budget_routes_to_give_up_at_max_turns` / `..._after_three_consecutive_tool_errors`; `test_error_counter_resets_after_a_successful_tool`; `test_write_with_same_idempotency_key_is_applied_once`; `test_outputs_check_ignores_case_and_commas`; port parity: each write tool's error messages match upstream for the pending/delivered status checks.
- **Integration (offline, FakeGateway scripted tool calls):** read → write → interrupt → reject → corrected write → approve → final reply, asserting `interventions=1` and executed writes; crash after first write, then resume on a SQLite saver reopened from disk, asserting `dedup_hits=1` and one effective write; crash then restart, asserting the second attempt sees the mutated store; budget 6 with a looping fake model gives `stop_reason="budget"` and a transfer call.
- **Lesson tests (lab template):** `build_lesson(recorded results fixture)` validates against the contract (all rules incl. L5, L8–L10, L21); claims hold on the fixture; `lab run langgraph-agent-hitl --offline --sample 3` replays cassettes.
- **Realistic seed data:** real τ-bench tasks `retail-test-000`, a cancel task and a return task (indices chosen at implementation, listed in `ATTRIBUTION.md`), with the store rows they touch.

## 12. Change requests raised by this lesson

**Contract:** none. Loops are drawn with flows on one `both` link by ascending `order`, conditional edges use `dashed`, and no self-loops are needed.

**Lab framework** (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-24 (OpenCode Go session header and quota stop; every live lesson);
  - EXT-1 (reasoning probe);
  - EXT-7 (lifespan for the saver pool; was LCR-5);
  - EXT-8 (`postgres_url`, `files`);
  - EXT-10 (cached-prompt estimates);
  - EXT-21 `agents` (was LCR-11).
- **Non-blocking:** EXT-19 (`fmt_diag`, `differs`; was LCR-8).
- **Rejected or not needed:**
  - LCR-10: `HttpFiles` at a pinned raw URL covers the GitHub source.
  - LCR-6: tool calls are counted from the variant output; tool latency is not a metric here.

**Infra:** INF-1 (reasoning off). Nothing else.

## 13. Resolved questions (wave 2 review)

1. **Single-shot:** kept and stated plainly (decisions: 12 tasks, scripted reviewer disclosed).
2. **Reviewer:** ground-truth-aware customer, an upper bound, disclosed (decisions). The tradeoff text mentions the policy-checklist alternative.
3. **n = 12:** fine (decisions). The recap carries the interval caveat, and `differs` writes the wording.
4. **Checkpointer:** Postgres for measured runs via `lifespan`; `InMemorySaver` in fake and replay; SQLite in the reopen test.
5. **`chat-large`:** unused (decisions). Revisit only if the probe shows baseline success < 20%, which would count as a small model failing a genuinely complex step.
