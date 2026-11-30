# Narrative & storyboard: `multi-agent-supervisor-mcp`

Lesson metadata:
- `title`: Multi-agent with supervisor and MCP
- `summary`: Four travel domains behind four MCP servers. One agent versus a supervisor with specialist workers on MultiWOZ goals, and a triage router that keeps multi-agent for the tasks that need it.
- `level`: advanced · `minutes`: 13 · `layout`: **7 cols × 4 rows**
- `goals`:
  1. "What MCP changes, and what it does not" → `mcp-servers`
  2. "How a supervisor delegates to specialist workers" → `supervisor`
  3. "The coordination tax on tasks that need no coordination" → `simple-supervisor`
  4. "Routing by task shape instead of supervisor-always" → `triage-router`

Placeholder convention: as in `.planning/lesson-langgraph-agent-hitl/narrative.md` (`{metric@variant}`, `{diag:key@variant}`, `{n}`, `{n:stratum}`, `{differs:metric@a|b}`, `example()` payloads). Slice ids (`single_mcp_one`, `supervisor_one`, `single_mcp_multi`, `supervisor_multi`, `routed_one`) resolve like variants (LCR-4).

## Base entities

| id | kind | label | sublabel | col,row (steps) |
|---|---|---|---|---|
| `user` | client | Traveller | MultiWOZ goal | 0,0 (all) |
| `router` | service | Triage | 1 call · JSON schema | 1,0 (6–7) |
| `agent` | agent | Travel agent | 10 tools · ReAct | 3,0 (1, 2, 4) |
| `supervisor` | agent | Supervisor | 4 handoff tools | 3,0 (3, 5, 6, 7) |
| `t_restaurant` | tool | Restaurant tools | find · get · book | 0,2 (1) |
| `t_hotel` | tool | Hotel tools | find · get · book | 2,2 (1) |
| `t_attraction` | tool | Attraction tools | find · get | 4,2 (1) |
| `t_train` | tool | Train tools | find · book | 6,2 (1) |
| `mcp_restaurant` | mcp_server | Restaurant MCP | stdio · 3 tools | 0,2 (2, 4) → 0,3 (3, 5–7) |
| `mcp_hotel` | mcp_server | Hotel MCP | stdio · 3 tools | 2,2 → 2,3 |
| `mcp_attraction` | mcp_server | Attraction MCP | stdio · 2 tools | 4,2 → 4,3 |
| `mcp_train` | mcp_server | Train MCP | stdio · 2 tools | 6,2 → 6,3 |
| `w_restaurant` | agent | Restaurant worker | 3 tools · ≤ 6 turns | 0,2 (3, 5–7) |
| `w_hotel` | agent | Hotel worker | 3 tools · ≤ 6 turns | 2,2 |
| `w_attraction` | agent | Attraction worker | 2 tools · ≤ 6 turns | 4,2 |
| `w_train` | agent | Train worker | 2 tools · ≤ 6 turns | 6,2 |

Cell checks: `agent` and `supervisor` share (3,0) but never appear in the same step; tools, MCP servers (row 2) and workers share row-2 cells only in different steps. Links from (3,0) and (1,0) to row 2 cross only row 1, which is always empty. `user–agent`/`user–supervisor` crosses (1,0) and (2,0), which are empty whenever `router` is absent.

Groups: steps 3, 5–7: `team_restaurant` "Restaurant team" = [`w_restaurant`, `mcp_restaurant`], same for hotel, attraction, train (one column each, no overlap). Steps 2 and 4: `mcp` "MCP servers · stdio" = the four servers (row 2 only).

---

## Step 1: `one-agent` (problem)

- **short:** One agent
- **title:** One travel agent, four domains, ten tools
- **body:**
  1. "Each task is a MultiWOZ goal from a traveller in Cambridge. For example: *an expensive Chinese restaurant in the north for one at 16:45 on Tuesday, and a train from Bishops Stortford arriving by 12:45*. The dataset ships the venue and timetable databases for restaurants, hotels, attractions and trains."
  2. "The baseline is one agent holding all 10 tools as plain Python functions. A task counts as solved when every booking matches the goal's constraints in the database, the requested details (phone, postcode, fee) are in the reply, and booking references are quoted. One agent solves **{success_rate@single_inproc}** of {n} tasks with **{llm_calls_per_request@single_inproc}** model calls each."
- **callout (insight):** "Ten tools is not tool sprawl. The question here is narrower: when does splitting the agent pay for itself?"
- **changes:** add "Single ReAct agent, 10 in-process tools"; add "Deterministic scoring against the MultiWOZ databases"
- **code (python, caption "A domain tool is a plain function"):**
  ```python
  @tool
  def find_restaurants(area: str | None = None, food: str | None = None,
                       pricerange: str | None = None, name: str | None = None) -> list[dict]:
      """Search Cambridge restaurants. Returns at most 5 matches."""
      return DB.search_restaurants(area=area, food=food, pricerange=pricerange, name=name)[:5]


  @tool
  def book_restaurant(name: str, people: int, day: str, time: str) -> str:
      """Book a table. Returns a booking reference or an error."""
      return DB.book("restaurant", name=name, people=people, day=day, time=time)


  agent = create_agent(model=ctx.chat_model("generator"),
                       tools=ALL_TOOLS, system_prompt=TRAVEL_PROMPT)
  ```
- **measurement:** `single_inproc`, n = 24
- **expected movement:** success 40–70%, 6–9 LLM calls, 4–7 tool calls, 0 handoffs, tool p50 < 1 ms.
- **scene:**
  - entities: `user` idle; `agent` active, badge "10 tools in one prompt" (neutral); `t_restaurant`, `t_train` active; `t_hotel`, `t_attraction` idle.
  - links: `user-agent` both; `agent-t_restaurant`, `agent-t_hotel`, `agent-t_attraction`, `agent-t_train` both (no labels).
  - flows: 0 `user→agent` request "goal", payload = 120-char preview of a sampled two-domain request; 1 `agent→t_restaurant` request "find_restaurants"; 2 `t_restaurant→agent` response; 3 `agent→t_restaurant` request "book_restaurant"; 4 `t_restaurant→agent` response "ref"; 5 `agent→t_train` request "find_trains"; 6 `t_train→agent` response; 7 `agent→t_train` request "book_train"; 8 `t_train→agent` response "ref"; 9 `agent→user` response "bookings + details".

## Step 2: `mcp-servers` (technique)

- **short:** Tools behind MCP
- **title:** Move each domain's tools behind its own MCP server
- **body:**
  1. "Each domain now runs as its own MCP server: a Python process built with the official `mcp` SDK and speaking JSON-RPC over stdio. The agent discovers the tools with `list_tools` at start-up. Tool names, schemas and prompts are identical to step 1, and a test asserts it."
  2. "The model sees the same input, so behaviour stays within noise: success {differs:success_rate@single_inproc|single_mcp}, **{tokens_per_request@single_mcp}** tokens per task. What changes is the tool round trip, **{tool_ms_p50@single_mcp}** at p50 against **{tool_ms_p50@single_inproc}** in-process. Who owns and deploys the tools changes too."
- **callout (insight):** "MCP is a deployment and ownership boundary. It does not make the model smarter, and it should not make it worse."
- **changes:** add "4 MCP servers over stdio: restaurant, hotel, attraction, train"; update "Tools discovered at start-up via list_tools"; remove "In-process tool functions"
- **code (python, caption "One FastMCP server per domain; one persistent session per server"):**
  ```python
  # servers/restaurant.py
  from mcp.server.fastmcp import FastMCP

  mcp = FastMCP("restaurant")

  @mcp.tool()
  def find_restaurants(area: str | None = None, food: str | None = None,
                       pricerange: str | None = None, name: str | None = None) -> list[dict]:
      """Search Cambridge restaurants. Returns at most 5 matches."""
      return DB.search_restaurants(area=area, food=food, pricerange=pricerange, name=name)[:5]

  if __name__ == "__main__":
      mcp.run(transport="stdio")


  # lab side: open each session once per run, not once per call
  params = StdioServerParameters(command="python", args=["-m", SERVER_MODULE["restaurant"]])
  async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
      await session.initialize()
      tools = await load_mcp_tools(session)
  ```
- **in_production:**
  1. "I reach for MCP when tools belong to different teams or are reused by several agents and clients: one server per system of record, versioned schemas, its own auth and its own logs. For one agent calling its own functions, an MCP hop is indirection with nothing to show for it."
  2. "Keep MCP sessions open for the life of the agent process. Spawning a stdio server per call looks fine in a demo and turns into seconds of latency under load."
- **measurement:** `single_mcp`, n = 24
- **expected movement:** success, calls, tokens within noise; tool p50 up by 1–5 ms; latency p50 roughly flat.
- **scene:**
  - entities: `user` idle; `agent` active, badge "tool p50 {tool_ms_p50@single_mcp}" (info); `mcp_restaurant`, `mcp_train` active; `mcp_hotel`, `mcp_attraction` idle. Tool entities removed.
  - links: `user-agent` both; `agent-mcp_restaurant` both, label "JSON-RPC · stdio"; `agent-mcp_hotel`, `agent-mcp_attraction`, `agent-mcp_train` both.
  - flows: as step 1 with `t_*` replaced by `mcp_*`; flow 1 label "call_tool find_restaurants".
  - groups: `mcp` "MCP servers · stdio".

## Step 3: `supervisor` (technique)

- **short:** Supervisor
- **title:** A supervisor that delegates to one worker per domain
- **body:**
  1. "The single agent becomes a supervisor and four workers. The supervisor has no domain tools. It has one handoff tool per worker, such as `ask_restaurant_worker(request)`, and it writes the final reply. Each worker is a small agent bound only to its own MCP server, with a domain prompt."
  2. "On all {n} tasks: success {differs:success_rate@single_mcp|supervisor}, **{handoffs_per_task@supervisor}** handoffs and **{llm_calls_per_request@supervisor}** model calls per task (one agent needed {llm_calls_per_request@single_mcp}), **{tokens_per_request@supervisor}** tokens. Every handoff is a worker loop plus a supervisor turn to read its report."
- **callout (warning):** "The supervisor re-reads every worker report. Multi-agent cost grows with handoffs, not with tools."
- **changes:** add "Supervisor with 4 handoff tools"; add "4 workers, each bound to one MCP server"; remove "Single agent with all tools"
- **code (python, caption "Handoffs are just tools that run another agent"):**
  ```python
  def handoff_tool(worker, domain: str):
      @tool(f"ask_{domain}_worker",
            description=f"Delegate one self-contained {domain} request to the specialist.")
      async def ask(request: str) -> str:
          out = await worker.ainvoke({"messages": [("user", request)]},
                                     {"recursion_limit": 14})
          return out["messages"][-1].content  # the worker's report

      return ask


  workers = {d: create_agent(model=ctx.chat_model("generator"),
                             tools=mcp_tools[d], system_prompt=WORKER_PROMPTS[d])
             for d in DOMAINS}

  supervisor = create_agent(model=ctx.chat_model("generator"),
                            tools=[handoff_tool(w, d) for d, w in workers.items()],
                            system_prompt=SUPERVISOR_PROMPT)
  ```
- **measurement:** `supervisor`, n = 24
- **expected movement:** LLM calls +30–80%; handoffs 1.2–2.5; tokens +10–50%; latency up; success ≈.
- **scene:**
  - entities: `user` idle; `supervisor` active, badge "{handoffs_per_task@supervisor} / task" (warning; renders e.g. "1.6 handoffs / task"); `w_restaurant`, `w_train` active; `w_hotel`, `w_attraction` idle; `mcp_*` at row 3, matching worker status.
  - links: `user-supervisor` both; `supervisor-w_restaurant` both, label "handoff"; `supervisor-w_hotel`, `supervisor-w_attraction`, `supervisor-w_train` both; `w_x-mcp_x` both (4).
  - flows: 0 `user→supervisor` request "goal"; 1 `supervisor→w_restaurant` request "ask_restaurant_worker", payload = a sampled handoff request; 2 `w_restaurant→mcp_restaurant` request "find + book"; 3 `mcp_restaurant→w_restaurant` response "ref"; 4 `w_restaurant→supervisor` response "report"; 5 `supervisor→w_train` request "ask_train_worker"; 6 `w_train→mcp_train` request "find + book"; 7 `mcp_train→w_train` response "ref"; 8 `w_train→supervisor` response "report"; 9 `supervisor→user` response "combined reply".
  - groups: four `team_*` groups.

## Step 4: `simple-single` (tradeoff)

- **short:** 1-domain: one agent
- **title:** Half the tasks touch one domain, and one agent handles them
- **body:**
  1. "MultiWOZ goals come in two shapes, so the sample is stratified: {n:one_domain} goals touch one domain and {n:two_domain} touch two. This step and the next show only the one-domain half."
  2. "Here the single MCP agent solves **{success_rate@single_mcp_one}** with **{llm_calls_per_request@single_mcp_one}** model calls, at **{cost_per_1k_usd@single_mcp_one}** per 1,000 tasks."
- **callout (insight):** "Read the slice, not the average. Averages hide where an architecture pays and where it only costs."
- **changes:** update "Slice: one-domain goals only (same runs as step 2)"
- **measurement:** `single_mcp_one` (slice), n = 12
- **expected movement:** success above the all-task value; 4–6 LLM calls; lowest cost so far.
- **scene:** as step 2. `mcp_hotel` active (example task is a hotel-only goal), other servers muted; `agent` badge "1 domain" (neutral). Flows: 0 `user→agent` request "goal" (payload from a sampled one-domain request); 1 `agent→mcp_hotel` request "find_hotels"; 2 `mcp_hotel→agent` response; 3 `agent→mcp_hotel` request "book_hotel"; 4 `mcp_hotel→agent` response "ref"; 5 `agent→user` response "booking + details". Group `mcp`.

## Step 5: `simple-supervisor` (tradeoff)

- **short:** 1-domain: supervisor
- **title:** The same one-domain tasks through the supervisor
- **body:**
  1. "With only one worker to call, the supervisor still spends a turn delegating and a turn reading the report: **{llm_calls_per_request@supervisor_one}** model calls against **{llm_calls_per_request@single_mcp_one}**, and **{cost_per_1k_usd@supervisor_one}** against **{cost_per_1k_usd@single_mcp_one}** per 1,000 tasks. Success {differs:success_rate@single_mcp_one|supervisor_one}."
  2. "On the two-domain half the comparison is {success_rate@single_mcp_multi} for one agent and {success_rate@supervisor_multi} for the supervisor. That half is where any benefit of specialisation would have to show up."
- **callout (warning):** "Multi-agent is not worth it when one prompt can hold the whole job. You pay the coordination tax on every request."
- **changes:** update "Slice: one-domain goals through the supervisor (same runs as step 3)"
- **measurement:** `supervisor_one` (slice), n = 12
- **expected movement:** +2–4 LLM calls; cost +30–80%; latency up; success ≈.
- **scene:** as step 3 with only `w_hotel` and `mcp_hotel` active, the others muted; `supervisor` badge "1 worker, 2 extra turns" (warning). Flows: 0 `user→supervisor` request "goal"; 1 `supervisor→w_hotel` request "ask_hotel_worker"; 2 `w_hotel→mcp_hotel` request "find + book"; 3 `mcp_hotel→w_hotel` response "ref"; 4 `w_hotel→supervisor` response "report"; 5 `supervisor→user` response "reply (restated)". Groups: four `team_*`.

## Step 6: `triage-router` (technique)

- **short:** Triage router
- **title:** Route by task shape: one-domain tasks skip the supervisor
- **body:**
  1. "One cheap structured-output call classifies which domains a request touches. One domain goes straight to that worker, which answers the traveller. Two or more go to the supervisor."
  2. "On all {n} tasks this costs **{cost_per_1k_usd@routed}** per 1,000 tasks against **{cost_per_1k_usd@supervisor}** for supervisor-always, and success {differs:success_rate@supervisor|routed}. Triage picked the wrong domain set for {diag:misroute_rate@routed} of tasks; it is scored against the goal's domains."
- **callout (tip):** "Route on cheap, checkable signals first. Spend coordination only where the task needs it."
- **changes:** add "Triage call returns {domains: [...]} via JSON schema"; update "One-domain tasks go to the worker directly"; update "Multi-domain tasks go to the supervisor"
- **code (python, caption "A router in front of the supervisor"):**
  ```python
  class Triage(BaseModel):
      domains: list[Literal["restaurant", "hotel", "attraction", "train"]]

  triage = ctx.chat_model("generator").with_structured_output(Triage, method="json_schema")


  async def handle(request: str) -> str:
      domains = set((await triage.ainvoke([("system", TRIAGE_PROMPT),
                                           ("user", request)])).domains)
      if len(domains) == 1:
          agent = workers[domains.pop()]  # skip the supervisor
      else:
          agent = supervisor
      out = await agent.ainvoke({"messages": [("user", request)]})
      return out["messages"][-1].content
  ```
- **in_production:**
  1. "Many multi-agent designs would be cheaper and easier to debug as one agent plus a router. I split when prompts start to conflict (different policies per domain), when a toolset is owned by another team, or when a worker needs a different model or different permissions. Each worker then gets its own eval set, so a regression points at one owner."
- **measurement:** `routed`, n = 24
- **expected movement:** cost between `single_mcp` and `supervisor`; handoffs below the supervisor's; misroute ≤ 15%.
- **scene:**
  - entities: `user` idle; `router` active, badge "{diag:misroute_rate@routed} misrouted" (neutral); `supervisor` idle; workers: `w_hotel` active, `w_restaurant` and `w_train` idle, `w_attraction` idle; `mcp_*` row 3.
  - links: `user-router` both; `router-supervisor` both, label "2+ domains"; `router-w_restaurant`, `router-w_hotel`, `router-w_attraction`, `router-w_train` **dashed** both (label on `router-w_hotel`: "1 domain: direct"); `supervisor-w_*` both (4); `w_*-mcp_*` both (4).
  - flows: task A (one domain): 0 `user→router` request "hotel goal"; 1 `router→w_hotel` request "1 domain: direct"; 2 `w_hotel→mcp_hotel` request "find + book"; 3 `mcp_hotel→w_hotel` response "ref"; 4 `w_hotel→router→user` response "reply". Task B (two domains): 5 `user→router` request "restaurant + train goal"; 6 `router→supervisor` request "2 domains"; 7 `supervisor→w_restaurant` request "handoff"; 8 `w_restaurant→supervisor` response "report"; 9 `supervisor→w_train` request "handoff"; 10 `w_train→supervisor` response "report"; 11 `supervisor→router→user` response "combined reply". Handoffs are drawn in sequence because the supervisor runs with `parallel_tool_calls=False`.
  - groups: four `team_*`.

## Step 7: `recap` (recap)

- **short:** Recap
- **title:** Split for ownership, route for cost
- **body:**
  1. "The tools stayed the same across three architectures. MCP moved ownership without changing behaviour. The supervisor cost {cost_per_1k_usd@supervisor} per 1,000 tasks against {cost_per_1k_usd@single_mcp} for one agent, and on one-domain tasks that bought nothing measurable. Triage keeps the supervisor for the tasks that span domains."
  2. "Sample: {n} MultiWOZ 2.1 test goals ({n:one_domain} one-domain, {n:two_domain} two-domain), one pass, the small model everywhere. At this size success rates carry intervals of about {diag:wilson_halfwidth@routed}. The cost and call-count differences are the robust result."
- **measurement:** `routed`, n = 24
- **scene:** as step 6 with all workers idle, `router` and `supervisor` active, no badges except `router` "{cost_per_1k_usd@routed} / 1k tasks" (good). Flows: 0 `user→router` request "goal"; 1 `router→w_hotel` request "1 domain"; 2 `w_hotel→router→user` response "reply"; 3 `user→router` request "goal"; 4 `router→supervisor` request "2+ domains"; 5 `supervisor→router→user` response "reply".

---

## Contract checks for this storyboard

- 7 steps: problem, technique, technique, tradeoff, tradeoff, technique, recap → L5 holds.
- `in_production` on steps 2 and 6 (L15).
- No self-loops; one link per pair. In step 6 `router–w_*` and `supervisor–w_*` are different pairs. Every flow hop is linked in its step (L9).
- `agent` and `supervisor` are distinct ids of kind `agent`; `t_*` (tool), `mcp_*` (mcp_server) and `w_*` (agent) never change kind (L16). `mcp_*` move rows between steps, which renders as a move animation.
- Groups never overlap (L11): `mcp` exists only in steps without `team_*`.
- Badge texts must render ≤ 24 chars: `build_lesson` asserts this on interpolated values (e.g. "1.6 handoffs" or "0.2 ms tool p50").
