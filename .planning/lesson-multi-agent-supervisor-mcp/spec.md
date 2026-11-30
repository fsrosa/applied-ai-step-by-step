---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Lesson `multi-agent-supervisor-mcp` — Multi-agent with supervisor and MCP

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins on conflict), `.planning/lesson-contract/spec.md` (confirmed), `.planning/lab/spec.md`, `.planning/infra/spec.md`, `.planning/lab-extensions/spec.md` (EXT ids), `.planning/infra-extensions/spec.md` (INF ids). Narrative and scenes: `narrative.md`. Observable behaviour: `scenarios.md`.

## 1. Summary & Goals

A travel-booking assistant for Cambridge covers four domains: restaurants, hotels, attractions and trains. Each domain's tools live behind its own MCP server. The lesson measures three architectures on the same tools and the same tasks:

1. **One agent** with all 10 tools, first as in-process functions, then over MCP (MCP is an ownership boundary, not a quality lever).
2. **Supervisor + four specialist workers**, each worker bound to one MCP server.
3. **Triage router**: one cheap structured call decides whether a task needs the supervisor or can go straight to one worker.

The central question is **when multi-agent is not worth it**. The sample is stratified into one-domain and two-domain goals, so the coordination cost is visible on the tasks where it buys nothing.

Scoring is deterministic against the dataset's databases. No LLM judge is used.

Catalog entry: id `multi-agent-supervisor-mcp`, title **"Multi-agent with supervisor and MCP"** (rule C3), level `advanced`, ~13 minutes.

## 2. Problem statement (reader-facing)

Teams split agents for two different reasons. One is ownership: tools belong to different systems and teams. The other is a hope that specialists are more accurate. MCP addresses the first. A supervisor architecture targets the second, and it charges a coordination cost on every request, whether or not the task needed coordination. The lesson measures that cost and shows a router that pays it only where the task spans domains.

## 3. Dataset & task source

### 3.1 Source (verified 2026-11-30)

| Field | Value |
|---|---|
| Name | MultiWOZ 2.1 (goals + domain databases) |
| URL | https://github.com/budzianowski/multiwoz |
| License | **MIT** (GitHub license API: `spdx_id: MIT`) |
| Revision pin | commit `fe0c8e65cfcd8462bd33c86e35f21addc84ca82b` (`master`, 2025-01-14) |
| Files used | `data/MultiWOZ_2.1.zip` → `data.json` (10,438 dialogues with `goal`), `testListFile.txt` (1,000 test ids), `restaurant_db.json`, `hotel_db.json`, `attraction_db.json`; `db/train_db.json` (timetable, not in the 2.1 zip) |
| Fetch | `HttpFiles` at raw URLs pinned to the commit (`https://github.com/budzianowski/multiwoz/raw/fe0c8e65cfcd8462bd33c86e35f21addc84ca82b/<path>`), sha256 locked. The loader reads `data.json` straight from the zip with `zipfile`; nothing is extracted outside the dataset cache. The SPDX id is recorded by hand from the GitHub license API (LCR-10 rejected). Pre-flight: the zip URL serves the archive, not a Git LFS pointer. |
| Redistributable | yes (MIT): a fixture of 4 goals + the DB rows they need may be committed with `ATTRIBUTION.md` |
| Data nature | crowd-sourced task goals and a public venue/timetable database for Cambridge, UK; no personal data |

`DatasetInfo(name="MultiWOZ 2.1 (test goals)", url="https://github.com/budzianowski/multiwoz", license="MIT", revision="fe0c8e65cfcd8462bd33c86e35f21addc84ca82b", subset="test goals over restaurant/hotel/attraction/train, no failure branches", redistributable=True)`.

### 3.2 Task construction (pure)

- A **goal** is the `goal` object of a test dialogue. Eligible goals use only the domains `restaurant`, `hotel`, `attraction` and `train`, have empty `fail_info` and `fail_book` in every domain, and touch 1 or 2 domains. Counts at the pin (computed 2026-11-30): **110 one-domain** and **369 two-domain** eligible test goals.
- **User request**: the goal's `message` list with HTML tags stripped, sentences joined, and a fixed second-to-first-person rewrite (`You are looking for` → `I am looking for`, `You want` → `I want`, `Make sure you get` → `Please give me`). The transform is a pure regex table, unit-tested on real goals. A goal whose message still contains `You ` after rewriting keeps the original sentence (it is understandable either way). The rewrite is listed in the lesson's methodology note.
- **Single-shot**: the traveller sends one message and never replies. The goal text contains every constraint, because MultiWOZ goal messages were written as complete instructions for crowd workers.
- Sample id = dialogue id (e.g. `MUL1598`); stratum = `one_domain` | `two_domain`.

### 3.3 Sample

- **`default_sample = 24`** (decisions: 16–24 goals are fine), `stratify=True` → 12 one-domain + 12 two-domain, the same tasks for every variant.
- Small on purpose: the per-lesson cap is US$0.50 and each task is a multi-call agent run. At n=12 per stratum the 95% Wilson interval on a success rate is about ±25 points. The lesson's robust results are cost, call counts and tokens; success differences are worded through `differs` (§6).

## 4. Tools and MCP servers

### 4.1 Domain tools (10)

Pure functions over the MultiWOZ DBs (read-only). Bookings are **stateless**: a booking validates its arguments against the DB and returns a deterministic reference `sha256(domain|canonical args)[:8].upper()`. So MCP servers can be shared across concurrent tasks, and scoring reads bookings from the transcript.

| Server | Tools |
|---|---|
| `restaurant` | `find_restaurants(area?, food?, pricerange?, name?)` → ≤ 5 compact rows; `get_restaurant(name)` → full row; `book_restaurant(name, people, day, time)` → ref |
| `hotel` | `find_hotels(area?, pricerange?, stars?, type?, parking?, internet?, name?)`; `get_hotel(name)`; `book_hotel(name, people, day, stay)` |
| `attraction` | `find_attractions(area?, type?, name?)`; `get_attraction(name)` |
| `train` | `find_trains(departure, destination, day, leave_after?, arrive_by?)` → ≤ 5 rows sorted by departure; `book_train(train_id, people)` |

Errors are returned as strings starting with `Error:` (unknown venue, invalid day or time).

### 4.2 MCP servers

- Four local **stdio** servers in Python, written with the official **`mcp`** SDK 2.3.x (`FastMCP`, `@mcp.tool()`, `mcp.run(transport="stdio")`). Each server is one module that imports the shared pure tool functions, so the in-process and MCP variants run identical logic and schemas.
- Client: `langchain-mcp-adapters` 0.3.x with **persistent sessions**: one `ClientSession` per server, opened once per run in the lesson's `lifespan` (EXT-7), with `load_mcp_tools(session)`. The adapter's default `get_tools()` opens a new session, and therefore spawns a new process, per tool call. That would turn tool latency into process start-up time; the lesson calls this out as a production gotcha.
- Servers are spawned as `python -m lab.lessons.multi_agent_supervisor_mcp.servers.<domain>` with the DB path passed in an env var (resolved from the dataset cache).

## 5. Variants and aliases

All agents use role `generator` → **`chat-small`** (`deepseek-v4.1-flash`). Triage uses role `generator` with JSON-schema structured output. `temperature=0`, `max_tokens=512`, `parallel_tool_calls=False`, reasoning off per deployment (INF-1, EXT-1).

| Step id | Variant / slice id | Kind | Architecture |
|---|---|---|---|
| `one-agent` | `single_inproc` | variant | One ReAct agent (`langchain.agents.create_agent` on `ctx.chat_model`), 10 in-process tools, step budget 12 turns. |
| `mcp-servers` | `single_mcp` | variant | Same agent and prompts; tools loaded from the 4 MCP servers. |
| `supervisor` | `supervisor` | variant | Supervisor agent (no domain tools) with 4 handoff tools `ask_<domain>_worker(request: str)`. Each worker is a ReAct agent bound to its MCP server's tools with a domain prompt (budget 6 turns). The supervisor writes the final reply (budget 6 turns). Hand-written handoff tools (no `langgraph-supervisor` dependency), so handoffs are explicit, counted and visible in code. |
| `simple-single` | `single_mcp_one` | **slice** (EXT-6) of `single_mcp`, stratum `one_domain` | — |
| `simple-supervisor` | `supervisor_one` | **slice** (EXT-6) of `supervisor`, stratum `one_domain` | — |
| `triage-router` | `routed` | variant | Triage call → `Triage(domains: list[Literal[...]])`. Exactly one domain → that worker answers the user directly. Otherwise → supervisor. |
| `recap` | reuses `routed` | | |

Additional slices computed for prose only: `single_mcp_multi`, `supervisor_multi`, `routed_one`, `routed_multi`.

No `supervisor_large` variant (decisions: `chat-large` only where a plan shows the small model fails a genuinely complex step; ~$0.25 more would also break the per-lesson cap).

## 6. Metrics

Declared order = chip order.

| id | label | format | precision | unit | better | description |
|---|---|---|---|---|---|---|
| `success_rate` | Tasks solved | percent | 0 | null | up | Share of goals where every domain is satisfied: the booked or named venue matches all goal constraints in the MultiWOZ database, booking details match, and requested details and booking references appear in the reply. |
| `llm_calls_per_request` | LLM calls / task | decimal | 1 | calls | down | Mean model calls per task across all agents, triage included. |
| `tool_calls_per_task` | Tool calls / task | decimal | 1 | calls | down | Mean domain tool calls per task (find, get, book). Handoffs are not counted here. |
| `handoffs_per_task` | Handoffs / task | decimal | 1 | handoffs | down | Mean delegations from the supervisor or router to a worker per task; 0 for a single agent. |
| `tokens_per_request` | Tokens / task | integer | 0 | tokens | down | Mean prompt + completion tokens over all model calls of a task. |
| `latency_p50_ms` | Latency p50 | duration_ms | 0 | null | down | Median wall time from request to final reply. |
| `tool_ms_p50` | Tool call p50 | duration_ms | 1 | null | down | Median time of one domain tool call as seen by the agent, pooled over all calls: in-process function, or MCP round trip over stdio with a persistent session. |
| `cost_per_1k_usd` | Cost / 1k tasks | usd | 2 | null | down | Mean model cost of 1,000 tasks at OpenCode Go list prices, cached-prompt discount included. |

### 6.1 Per-sample scoring (`scoring.py`, pure)

Input: goal + `TravelOutput(final_reply, tool_trace: list[ToolEvent(name, args, result, ok, ms, agent)], handoffs, triage_domains | None)`.

Per domain `d` in the goal:
- **Venue constraints (`info`)**: for `restaurant` and `hotel`, the venue of the last successful `book_<d>`. For `attraction`, the first DB attraction named in the final reply that satisfies the constraints, or else the first one named at all. For `train`, the `train_id` of the last successful `book_train`. The domain fails if no venue is found, if it violates any `info` constraint, or if the train violates `leaveAt ≥` / `arriveBy ≤` (times as `HH:MM`). Values are normalized with MultiWOZ's usual equivalences (`moderate`/`moderately priced`, `guesthouse`/`guest house`, `free` parking/internet ≡ `yes`), from a fixed table in `scoring.py`.
- **Booking (`book`, when not `invalid`)**: the booking args equal the goal's `people`, `day`, `time` / `stay` (case-insensitive), and the returned reference appears in the final reply.
- **Requested attributes (`reqt`)**: each requested DB field of the chosen venue (phone, postcode, address, entrance fee, price, trainID, duration, …) appears in the reply after normalization (digits only for phones, lowercase and no spaces for postcodes).
- `domain_ok[d] = venue_ok and booking_ok and reqt_ok`; `solved = all(domain_ok)`.

Scores: `solved: bool`, `handoffs: float`, `tool_calls: float`, `misrouted: bool | None` (routed only: triage domain set ≠ goal domain set), `domains_ok_share: float` (diagnostic). Tool latency comes from `SampleRecord.stages["tool"]` (EXT-11), not from scores.

Aggregators: `rate("solved")`, `llm_calls_per_request(roles=("generator",))`, `mean_score("tool_calls")`, `mean_score("handoffs")`, `tokens_per_request(("generator",))`, `latency_p(50)`, `stage_latency_p("tool", 50, pooled=True)` (EXT-11), `cost_per_1k(("generator",))`. `MetricDef`s use the canonical factories (`llm_calls_per_request(label="LLM calls / task")`, `tokens_per_request(label="Tokens / task")`; one sample is one task). `tool_ms_p50` is a lesson-local `MetricDef`.

All metrics are measured at every step; no nulls.

### 6.2 Expected movement (hypotheses)

| Step | Hypothesis |
|---|---|
| `one-agent` | success 40–70%; 6–9 LLM calls; 4–7 tool calls; 0 handoffs; 15–30k tokens; tool p50 < 1 ms |
| `mcp-servers` | success, calls and tokens within noise of step 1; tool p50 1–5 ms |
| `supervisor` | success within ±15 pts of `single_mcp`; LLM calls +30–80%; handoffs 1.2–2.5; tokens +10–50%; latency up |
| `simple-single` | success higher than the all-task average; 4–6 LLM calls |
| `simple-supervisor` | +2–4 LLM calls vs `single_mcp_one`; cost up 30–80%; success ≈ |
| `triage-router` | cost between single and supervisor; misroute ≤ 15% |

## 7. Claims (export fails if any does not hold)

| # | Claim | `holds(results)` |
|---|---|---|
| C1 | MCP adds tool-call latency over in-process functions | `single_mcp.tool_ms_p50 > single_inproc.tool_ms_p50` |
| C2 | The single agent never hands off | `single_inproc.handoffs_per_task == 0 and single_mcp.handoffs_per_task == 0` |
| C3 | The supervisor makes more model calls than one agent | `supervisor.llm_calls_per_request > single_mcp.llm_calls_per_request` |
| C4 | The supervisor uses more tokens than one agent | `supervisor.tokens_per_request > single_mcp.tokens_per_request` |
| C5 | On one-domain tasks the supervisor costs more than one agent | `supervisor_one.cost_per_1k_usd > single_mcp_one.cost_per_1k_usd` |
| C6 | Routing by task shape is cheaper than supervisor-always | `routed.cost_per_1k_usd < supervisor.cost_per_1k_usd` |
| C7 | Routing sends one-domain tasks to fewer handoffs | `routed_one.handoffs_per_task < supervisor_one.handoffs_per_task` |

Success wording in prose is computed with `differs` (EXT-19), never asserted as a claim. `routed_one` is a prose slice, so C7 reads it from `results.variants` like any slice (EXT-6).

## 8. Cost estimate

### 8.1 Prices (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models`, captured 2026-11-30, `pricing.toml` version `2026-11-30-go`, USD per 1M tokens)

| Model (alias) | Input | Cached read | Output |
|---|---|---|---|
| `deepseek-v4.1-flash` (`chat-small`) | $0.15 | $0.003 | $0.60 |

Costs are at Go list prices (decisions: "Cost metric"); runs avoid Go's 2× windows. All agents of one task share one `x-opencode-session` (EXT-24).

### 8.2 Model

Per single-agent task: ~7 calls × ~3.0k prompt (prompt + 10 tool schemas ≈ 1.6k prefix, plus history) ≈ 21k input, ~0.7k output. Prefix caching is assumed at ~75% of input.

| Per task (single) | Cached 75% | No cache |
|---|---|---|
| USD | $0.0013 | $0.0036 |

Multipliers: `single_inproc` 1.0, `single_mcp` 1.0, `supervisor` 1.3, `routed` 1.1 → 4.4 × 24 tasks = 105.6 task-equivalents. Slices are free (no extra runs).

| Lesson total | Cached 75% | No cache |
|---|---|---|
| USD | **$0.13** | ≈ $0.38 |

Pre-run guard (× 1.5): $0.20 with cached estimates (EXT-10), $0.57 without. Without EXT-10 the run drops to n = 20 (4.4 × 20 × $0.0036 × 1.5 ≈ $0.47). Tokens: ≈ 2.3M × 1.5 ≈ 3.4M, under the 5M per-run cap.

### 8.3 Budget gate

1. Probe: `lab run multi-agent-supervisor-mcp --variant single_mcp --variant supervisor --sample 2 --max-usd 0.05`. The probe measures cost per task for each architecture.
2. n = the largest even number ≤ 24 with n × (2 × cost_single + cost_supervisor + 1.1 × cost_single) ≤ $0.40, using measured per-task costs. n stays even so the strata are balanced, with a minimum of 16. If the formula gives < 16, drop `single_inproc` and turn step 1 into a non-measured problem step. Its numbers are then null, and the MCP step becomes the baseline. Record the choice in `provenance.notes`.
3. Full run `--max-usd 0.50`.

## 9. Resources

| Resource | Choice |
|---|---|
| MCP servers | 4 × stdio, Python `mcp` 2.3.x `FastMCP`; module `servers/<domain>.py`; DB path via env |
| MCP client | `langchain-mcp-adapters` 0.3.x, persistent `ClientSession` per server for the whole run (`lifespan`, EXT-7) |
| Agents | `langchain.agents.create_agent` (LangChain ≥ 1.0 over LangGraph 1.2.x) with `ctx.chat_model("generator")`; hand-written handoff tools |
| Checkpointer | none needed (single-shot, no interrupts); in-memory graph state only |
| Tool timing | `ToolMeteringCallback` records each domain tool call as stage `tool` (EXT-11), client-side, so MCP calls include the stdio round trip; handoff tools carry `metadata={"lab_stage": "handoff"}` |
| Infra changes | INF-1 only (reasoning off); servers are subprocesses of the lab |

## 10. Layered Architecture Plan (Inside-Out)

Package `lab/src/lab/lessons/multi_agent_supervisor_mcp/` (abbrev. `P/`).

- **Layer 1: Derivers (pure)**
  - `P/goals.py`: `eligible(goal)`, `goal_domains(goal)`, `goal_to_request(goal) -> str` (strip HTML + rewrite table), `stratum(goal)`.
  - `P/db.py`: `TravelDB` (load four JSON tables), `search_<domain>(...)`, `get_<domain>(name)`, `normalize(field, value)`.
  - `P/tools.py`: the 10 tool functions over `TravelDB`, `booking_ref(domain, args)`, `TOOLS_BY_DOMAIN`.
  - `P/scoring.py`: per-domain checks and `score(goal, output) -> Scores`.
  - `P/metrics.py`: `METRICS` incl. `pooled_percentile`.
  - `P/prompts.py`: travel prompt, supervisor prompt, 4 worker prompts, triage prompt (constants; variant `version` bumps on change).
  - `P/scenes.py`, `P/narrative.py`: `build_lesson(results)`, `CLAIMS`.
- **Layer 2: Orchestration**
  - `P/agents.py`: `build_single(model, tools)`, `build_workers(model, tools_by_domain)`, `build_supervisor(model, workers)`, `handoff_tool(worker, domain, recorder)`, `route(triage, request)`.
  - `P/variants.py`: four variants; output `TravelOutput`.
  - `P/__init__.py`: `LESSON = LessonModule(id="multi-agent-supervisor-mcp", roles={"generator"}, dataset=SOURCE, default_sample=24, sample_seed=707, stratify=True, variants=[...], slices=[...] (EXT-6), score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, lifespan=lifespan, source_paths=("servers/", "prompts.py", "tools.py") (EXT-20))`.
- **Layer 3: Adapters**
  - `P/servers/{restaurant,hotel,attraction,train}.py` + `P/servers/_common.py`: FastMCP servers (thin wrappers over `P/tools.py`).
  - `P/resources.py`: `prepare` loads the DBs through `pctx.files`; `lifespan` (EXT-7) opens 4 stdio sessions for the run, exposes `{domain: [BaseTool]}` for both in-process and MCP modes, and closes the sessions on exit.
  - Dataset source: `HttpFiles` at the pinned commit for the zip and `db/train_db.json`; the loader reads the zip in place.
- **Layer 4: Entrypoints**: registry entry only. The servers have `__main__` blocks for manual inspection with the MCP inspector.

## 11. Files Impacted

- **Create:** the package above; `lab/tests/lessons/multi_agent_supervisor_mcp/{test_goals,test_db_tools,test_scoring,test_mcp_servers,test_agents_offline,test_build_lesson}.py`; fixtures `lab/tests/fixtures/datasets/multi-agent-supervisor-mcp/` (4 goals: 2 one-domain, 2 two-domain, plus the DB rows they need, `ATTRIBUTION.md`), results JSONL, ≤ 5 cassettes per variant.
- **Modify:** `lab/src/lab/lessons/__init__.py`; `lab/datasets.lock.toml`; (extra `agents` comes from EXT-21).
- **Generated:** `lessons/multi-agent-supervisor-mcp.json`.

## 12. Testing & Verification Strategy

- **Unit:** `test_goal_message_becomes_a_first_person_request` (real goal `MUL1598`); `test_goals_with_failure_branches_are_excluded`; `test_eligible_counts_match_the_pinned_revision` (110 / 369); `test_booking_reference_is_deterministic`; `test_train_must_arrive_before_the_requested_time`; `test_requested_phone_is_found_with_any_spacing`; `test_a_booking_for_the_wrong_day_fails_the_domain`; `test_attraction_named_in_reply_satisfies_area_and_type`; `test_two_domain_task_is_solved_only_if_both_domains_are`.
- **Adapter:** spawn each MCP server over stdio in-test, `list_tools` names/schemas equal the in-process `convert_to_openai_tool` schemas (guarantees the same model input in steps 1 and 2); one `call_tool` round trip per server; persistent session reused for 20 calls.
- **Integration (FakeGateway):** single agent finds and books; supervisor issues two handoffs and composes the reply; triage with one domain skips the supervisor; handoff counts and tool traces recorded with agent attribution.
- **Lesson template:** `build_lesson` validates on recorded results, claims hold, offline replay `--sample 4`.

## 13. Change requests raised by this lesson

**Contract:** none.

**Lab framework** (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-24 (OpenCode Go session header and quota stop; every live lesson);
  - EXT-1 (reasoning probe);
  - EXT-6 (slices; was LCR-4);
  - EXT-7 (lifespan for MCP sessions; was LCR-5);
  - EXT-11 (tool stage timing and `stage_latency_p(..., pooled=True)`; was LCR-6);
  - EXT-21 `agents` (`langchain>=1` for `create_agent`, `mcp`, `langchain-mcp-adapters`; was LCR-11).
- **Non-blocking:**
  - EXT-10 (cached estimates; without it n drops to 20);
  - EXT-19 (`fmt_diag`, `differs`; was LCR-8);
  - EXT-20 (`source_paths`; was LCR-9).
- **Rejected:** LCR-10. `HttpFiles` at a pinned commit plus zip reading in the loader covers it.

**Infra:** INF-1 (reasoning off). Nothing else.

## 14. Resolved questions (wave 2 review)

1. **Attraction scoring:** accept "named in the reply" and describe it in the metric tooltip.
2. **`supervisor_large`:** no (decisions on `chat-large`).
3. **Multi-domain slices:** prose only. Steps stay at 7.
4. **Supervisor implementation:** hand-written handoff tools; a tip mentions `langgraph-supervisor`.
5. **Person rewrite:** keep the deterministic rewrite and list it in the methodology note.
