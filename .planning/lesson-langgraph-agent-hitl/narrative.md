# Narrative & storyboard: `langgraph-agent-hitl`

Lesson metadata (for `build_lesson`):
- `title`: LangGraph agent with human-in-the-loop
- `summary`: A retail support agent with 15 tools: explicit state, checkpoints that survive a crash, human approval before risky writes, and step budgets that stop runaway loops.
- `level`: advanced · `minutes`: 14 · `layout`: **6 cols × 4 rows**
- `goals`:
  1. "Why unreviewed write tools are the real risk" → `no-brakes`
  2. "What a crash costs when nothing was saved" → `crash-mid-task`
  3. "Checkpoints plus idempotency keys make resume safe" → `checkpoint-resume`
  4. "Human approval with `interrupt()` and `Command(resume=...)`" → `approve-writes`
  5. "Step budgets that end in a handoff, not an exception" → `step-budget`

## Placeholder convention

Numbers in prose, badges and payloads are never typed by hand (lab §4.4):
- `{metric@variant}` → `lab.authoring.fmt_metric(results, variant, metric)` (contract formatting).
- `{diag:key@variant}` → `fmt_diag(results, variant, key, ...)` (EXT-19), e.g. `crash_rate`, `dedup_hits_total`, `tool_calls_p95`.
- `{n}` → `results.variants[v].sample_size`; `{model:generator}` → upstream id from `results.provenance.models` (role `generator`).
- `{differs:metric@a|b}` → `differs(results, metric, a, b)` (EXT-19), a computed sentence: "changes from A to B" when Wilson intervals do not overlap, otherwise "is A versus B, inside the noise at n={n}".
- Payload previews come from `example(results, variant, where=...)`, truncated to 120 chars.

## Base entities (positions are fixed across steps; ids keep their kind)

| id | kind | label | sublabel | col,row | first step |
|---|---|---|---|---|---|
| `customer` | client | Customer | τ-bench retail brief | 0,1 | 1 |
| `llm` | llm | LLM | `{model:generator}` | 1,0 | 1 |
| `agent` | agent | Support agent | LangGraph StateGraph | 2,1 | 1 |
| `read_tools` | tool | Read tools | 7 lookups | 4,0 | 1 |
| `write_tools` | tool | Write tools | 7 actions | 4,2 | 1 |
| `store` | database | Retail store | users · orders · products | 5,1 | 1 |
| `ckpt` | checkpointer | Checkpoints | Postgres · per step | 2,3 | 3 |
| `gate` | validator | Approval gate | interrupt() | 3,2 | 4 |
| `reviewer` | human | Reviewer | scripted customer | 3,3 | 4 |
| `escalation` | queue | Human queue | transfer_to_human_agents | 0,3 | 5 |

Cell check: no two entities share a cell. Long links pass only through cells that are empty in that step (`customer–agent` via (1,1); `agent–read_tools` via (3,0)/(3,1); `agent–write_tools` via (3,1)/(3,2) only while `gate` is absent; `agent–ckpt` via (2,2); `agent–escalation` via (1,2)).

Group `graph` "LangGraph graph": members `agent`, `read_tools`, `write_tools` (+ `gate` from step 4). The bounding box covers cols 2–4, rows 0–2; `llm`, `store`, `ckpt`, `reviewer` stay outside.

---

## Step 1: `no-brakes` (problem)

- **short:** No brakes
- **title:** One agent, 15 tools, and nothing between a guess and a refund
- **body:**
  1. "Each task comes from τ-bench retail: a customer brief such as *\"exchange the mechanical keyboard for one with clicky switches\"*, a mock store with users, orders and products, and 15 tools. Seven of them change data: cancel, modify, return, exchange."
  2. "The first version is the textbook loop. The model picks a tool, the tool runs, the result goes back, and it repeats until the model answers. It solves **{success_rate@graph_baseline}** of tasks. In **{wrong_write_rate@graph_baseline}** it executed a write the customer never asked for."
- **callout (warning):** "A wrong read costs tokens. A wrong write costs money and trust, and a retry cannot take it back."
- **changes:** add "Agent loop: LLM ↔ 15 tools, recursion limit 50"; add "Mock retail store, fresh copy per task"
- **code (python, caption "The textbook tool loop"):**
  ```python
  graph = StateGraph(AgentState)
  graph.add_node("agent", call_model)          # LLM with 15 tools bound
  graph.add_node("tools", ToolNode(TOOLS))
  graph.add_edge(START, "agent")
  graph.add_conditional_edges("agent", tools_condition)  # tool call -> tools, else END
  graph.add_edge("tools", "agent")
  app = graph.compile()

  result = await app.ainvoke(
      {"messages": [("user", task.brief)]},
      {"recursion_limit": 50},
  )
  ```
- **measurement:** `graph_baseline`, n = 12
- **expected movement (hypothesis):** success 30–55%, wrong writes 10–35%, 7–11 tool calls, 40–70k tokens per task.
- **scene:**
  - entities: `customer` idle; `llm` active; `agent` active; `read_tools` active; `write_tools` warning, badge `{wrong_write_rate@graph_baseline} wrong` (bad); `store` idle.
  - links: `customer-agent` both; `agent-llm` both; `agent-read_tools` both, label "read"; `agent-write_tools` both, label "write, unreviewed"; `read_tools-store` end; `write_tools-store` end.
  - flows (order): 0 `customer→agent` request "brief", payload = first 120 chars of a real sampled brief; 1 `agent→llm` request; 2 `llm→agent` response "tool call"; 3 `agent→read_tools→store` request "get_order_details"; 4 `store→read_tools→agent` response; 5 `agent→llm` request; 6 `llm→agent` response "write call"; 7 `agent→write_tools→store` request "exchange items", payload from a sampled wrong write; 8 `agent→customer` response "reply".
  - groups: `graph` = agent, read_tools, write_tools.

## Step 2: `crash-mid-task` (problem)

- **short:** Crash mid-task
- **title:** The process dies right after a write. Now what?
- **body:**
  1. "Agent runs last tens of seconds and many calls. Deploys, OOM kills and node restarts happen inside that window. We inject a crash right after the first write commits, before the graph has saved anything."
  2. "With no saved state the only option is to start over. The rerun reads everything again and pays for every call again: **{tokens_per_request@crash_restart}** tokens per task against **{tokens_per_request@graph_baseline}**. It also meets a store that has already changed. The order it wants to cancel is no longer pending. Success {differs:success_rate@graph_baseline|crash_restart}."
- **callout (insight):** "Restarting from zero is not neutral. The world moved on, and the second attempt starts from a stale picture of it."
- **changes:** add "Crash injected after the first committed write"; update "Recovery = rerun the task from scratch"
- **code (python, caption "Deterministic crash injection"):**
  ```python
  class CrashAfterFirstWrite:
      """Simulates a process kill after a write commits, before the checkpoint."""

      def __init__(self) -> None:
          self.armed = True

      def after_tool(self, name: str) -> None:
          if self.armed and name in WRITE_TOOLS:
              self.armed = False
              raise SimulatedCrash(name)

  try:
      out = await app.ainvoke(task_input, cfg)
  except SimulatedCrash:
      out = await app.ainvoke(task_input, new_thread(cfg))  # start over
  ```
- **measurement:** `crash_restart`, n = 12
- **expected movement:** tokens +30–70%, latency up, success ≤ baseline, tool calls up.
- **scene:**
  - entities: as step 1; `agent` error, badge "crashed after write" (bad); `write_tools` warning, badge "already applied" (warning); `store` warning.
  - links: as step 1 (`agent-write_tools` label "write").
  - flows: 0 `customer→agent` request "brief"; 1 `agent→write_tools→store` request "cancel_pending_order"; 2 `write_tools→agent` error "process killed"; 3 `customer→agent` request "rerun from scratch"; 4 `agent→read_tools→store` request "re-read everything"; 5 `agent→write_tools` error "order no longer pending"; 6 `agent→customer` response "reply".
  - groups: `graph`.

## Step 3: `checkpoint-resume` (technique)

- **short:** Checkpoints
- **title:** Checkpoint every step, resume the thread instead of the task
- **body:**
  1. "LangGraph saves graph state after every step to a checkpointer, keyed by `thread_id`. Ours is Postgres. After the crash the runner calls the same thread again with no new input, and the graph continues from the last saved step."
  2. "Resume has its own trap. The crash hit after the write but before the checkpoint, so the write step runs again. Write tools take an idempotency key derived from the tool call id, so the replay returns the stored result and changes nothing ({diag:dedup_hits_total@crash_resume} replayed writes absorbed). Tokens fall back to **{tokens_per_request@crash_resume}** per task."
- **callout (tip):** "Checkpoints give you resume. Idempotency keys make resume safe. You need both."
- **changes:** add "Postgres checkpointer (AsyncPostgresSaver)"; add "Idempotency key on every write tool"; update "Recovery = resume the same thread_id"
- **code (python, caption "Resume from the last checkpoint; replayed writes are no-ops"):**
  ```python
  async with AsyncPostgresSaver.from_conn_string(PG_URL) as saver:
      await saver.setup()
      app = graph.compile(checkpointer=saver)
      cfg = {"configurable": {"thread_id": f"{run_id}:{task.id}"}}
      try:
          out = await app.ainvoke({"messages": [("user", task.brief)]}, cfg)
      except SimulatedCrash:
          out = await app.ainvoke(None, cfg)  # continue from the last checkpoint


  def cancel_pending_order(store, order_id: str, reason: str, *, idempotency_key: str) -> str:
      if (done := store.idempotency.get(idempotency_key)) is not None:
          return done  # replayed call: same answer, no second effect
      result = _cancel(store, order_id, reason)
      store.idempotency[idempotency_key] = result
      return result
  ```
- **in_production:**
  1. "Checkpoints cover resume inside one agent run. When the work spans hours, waits on people or has to survive deploys with per-step retries and timeouts, I put a durable workflow engine such as Temporal around the agent. The workflow owns retries and timers, each agent run is an activity, and the graph checkpoint is only the inner state."
  2. "Every write tool gets an idempotency key and an audit record before a model is allowed to call it. That rule prevents a whole class of incidents that no prompt change can."
- **measurement:** `crash_resume`, n = 12
- **expected movement:** tokens back within ~10% of baseline; success ≈ baseline; latency slightly above baseline (checkpoint writes).
- **scene:**
  - entities: as step 1 plus `ckpt` active, badge "saved after every step" (info); `agent` active, badge "resumed" (good); `write_tools` idle, badge "replay = no-op" (good).
  - links: as step 1 plus `agent-ckpt` both, label "save / load".
  - flows: 0 `customer→agent` request "brief"; 1 `agent→ckpt` event "checkpoint"; 2 `agent→write_tools→store` request "cancel_pending_order"; 3 `write_tools→agent` error "process killed"; 4 `ckpt→agent` response "resume thread"; 5 `agent→write_tools` request "same key, no effect"; 6 `agent→ckpt` event "checkpoint"; 7 `agent→customer` response "reply".
  - groups: `graph`.

## Step 4: `approve-writes` (technique)

- **short:** Human approval
- **title:** Pause before every write and let a human say yes or no
- **body:**
  1. "Writes now route through an approval node that calls `interrupt()`. The graph stops, the checkpoint holds the pending tool call, and the run continues only when it receives `Command(resume=decision)`. Reads still run freely."
  2. "The reviewer is scripted so runs are reproducible. It plays the customer, who knows what they asked for, and approves a write only if it matches one of the task's expected actions. That makes it an upper bound on a real reviewer, and it makes wrong writes **{wrong_write_rate@hitl_approval}** by construction."
  3. "What the step measures is how often the agent needed correcting: **{interventions_per_task@hitl_approval}** rejections per task. The agent receives each rejection as a tool result and tries again. Success {differs:success_rate@crash_resume|hitl_approval}."
- **callout (warning):** "The gate makes bad writes impossible. It does not make good outcomes likely, and every rejection costs human time."
- **changes:** add "Approval node with interrupt() before write tools"; add "Scripted reviewer: approves expected actions only"; update "Write edge is now conditional"
- **code (python, caption "Interrupt before writes, resume with the decision"):**
  ```python
  def route(state: AgentState) -> str:
      calls = state["messages"][-1].tool_calls
      if not calls:
          return END
      return "approval" if calls[0]["name"] in WRITE_TOOLS else "read_tools"


  def approval(state: AgentState) -> Command:
      call = state["messages"][-1].tool_calls[0]
      decision = interrupt({"tool": call["name"], "args": call["args"]})
      if decision["approved"]:
          return Command(goto="write_tools")
      rejected = ToolMessage(f"Rejected by reviewer: {decision['reason']}",
                             tool_call_id=call["id"])
      return Command(goto="agent", update={"messages": [rejected]})


  out = await app.ainvoke(task_input, cfg)
  while "__interrupt__" in out:
      pending = out["__interrupt__"][0].value
      out = await app.ainvoke(Command(resume=reviewer.decide(pending, task)), cfg)
  ```
- **measurement:** `hitl_approval`, n = 12
- **expected movement:** wrong writes → 0%; rejections 0.2–0.8 per task; tokens +5–20%; success ≥ step 3.
- **scene:**
  - entities: `customer` idle; `llm` active; `agent` active; `read_tools` active; `gate` active, badge "pauses every write" (info); `write_tools` active, badge "{wrong_write_rate@hitl_approval} wrong" (good); `store` idle; `ckpt` idle, badge "holds pending call"; `reviewer` active, badge "{interventions_per_task@hitl_approval} rejected" (warning; renders e.g. "0.42 per task rejected", 22 chars).
  - links: `customer-agent` both; `agent-llm` both; `agent-read_tools` **dashed** both, label "read call"; `agent-gate` **dashed** end, label "write call"; `gate-write_tools` end; `gate-reviewer` both, label "interrupt / resume"; `read_tools-store`; `write_tools-store`; `agent-ckpt` both. (`agent-write_tools` removed.)
  - flows: 0 `customer→agent` request "brief"; 1 `agent→read_tools→store` request "get_order_details"; 2 `agent→gate` request "exchange_delivered_order_items", payload from a sampled rejected proposal; 3 `gate→reviewer` event "interrupt()"; 4 `reviewer→gate` response "rejected: not what I asked"; 5 `gate→agent` response "rejection as tool result"; 6 `agent→gate` request "corrected exchange"; 7 `gate→reviewer` event "interrupt()"; 8 `reviewer→gate` response "approved"; 9 `gate→write_tools→store` request "write"; 10 `agent→customer` response "reply".
  - groups: `graph` = agent, read_tools, gate, write_tools.

## Step 5: `step-budget` (technique)

- **short:** Step budget
- **title:** A step budget and an error cap turn runaway loops into handoffs
- **body:**
  1. "Some tasks never converge. The agent re-reads the same order, retries a tool with the same bad arguments, or second-guesses itself. In the previous step the slowest 5% of tasks needed {diag:tool_calls_p95@hitl_approval} or more tool calls, and a recursion limit only ends that with an exception."
  2. "State now carries a turn counter and a consecutive-error counter. At 12 model turns or 3 tool errors in a row, a conditional edge sends the run to a `give_up` node, which transfers the case to a human queue with a summary. {limit_stop_rate@hitl_budget} of tasks end there, and success {differs:success_rate@hitl_approval|hitl_budget}."
- **callout (tip):** "Fail into a handoff, not into an exception. A summary for a person is worth more than a stack trace."
- **changes:** add "turns + consecutive tool_errors in graph state"; add "give_up node → transfer_to_human_agents(summary)"; update "Tool errors go back to the model as tool results"
- **code (python, caption "Budgets live in state, not in the recursion limit"):**
  ```python
  class AgentState(MessagesState):
      turns: int
      tool_errors: int  # consecutive; reset after a successful tool call

  MAX_TURNS, MAX_TOOL_ERRORS = 12, 3


  def route(state: AgentState) -> str:
      if state["turns"] >= MAX_TURNS or state["tool_errors"] >= MAX_TOOL_ERRORS:
          return "give_up"
      calls = state["messages"][-1].tool_calls
      if not calls:
          return END
      return "approval" if calls[0]["name"] in WRITE_TOOLS else "read_tools"


  def give_up(state: AgentState) -> dict:
      summary = summarize_progress(state["messages"])  # deterministic, no LLM call
      note = transfer_to_human_agents(summary=summary)
      return {"messages": [AIMessage(note)]}
  ```
- **in_production:**
  1. "I keep budgets in graph state, where they are visible in traces and adjustable per tool or per tenant, rather than relying on the framework's recursion limit. Every budget stop is logged with its trajectory, and those trajectories become the next eval cases."
- **measurement:** `hitl_budget`, n = 12
- **expected movement:** budget stops 0–15%; p95 tool calls bounded; tokens and cost ≤ step 4; success ≈ step 4.
- **scene:**
  - entities: as step 4 plus `escalation` idle, badge "{limit_stop_rate@hitl_budget} handed off" (neutral); `agent` badges "≤ 12 turns" (info), "3 errors → handoff" (info).
  - links: as step 4 plus `agent-escalation` **dashed** end, label "give_up".
  - flows: 0 `customer→agent` request "brief"; 1 `agent→read_tools→store` request "get_order_details"; 2 `store→read_tools→agent` response "Error: order not found"; 3 `agent→read_tools` request "same call again"; 4 `read_tools→agent` response "Error: order not found"; 5 `agent→escalation` event "handoff + summary", payload = a sampled `give_up` summary.
  - groups: `graph`.

## Step 6: `tight-budget` (tradeoff)

- **short:** Tighter budget
- **title:** Halve the budget: cheaper, and more tasks handed to people
- **body:**
  1. "The budget is a dial, not a constant. At 6 turns, cost drops to **{cost_per_1k_usd@hitl_budget_tight}** per 1,000 tasks (from {cost_per_1k_usd@hitl_budget}), and {limit_stop_rate@hitl_budget_tight} of tasks go to the human queue."
  2. "Success {differs:success_rate@hitl_budget|hitl_budget_tight}. Many τ-bench tasks need six or more tool calls just to authenticate the customer, read the order and look up two products. Set the budget from the step counts of tasks that succeed, not from a cost target."
- **callout (insight):** "A budget shorter than a correct trajectory does not save money. It moves the work to a person."
- **changes:** update "MAX_TURNS 12 → 6"
- **measurement:** `hitl_budget_tight`, n = 12 (dropped if the budget gate in spec §7.3 says so)
- **expected movement:** cost −20–40%; budget stops 30–70%; success down.
- **scene:** as step 5 with `agent` badge "≤ 6 turns" (warning) and "3 errors → handoff" (info); `escalation` active, badge "{limit_stop_rate@hitl_budget_tight} handed off" (warning); flows: 0 `customer→agent` request "brief"; 1 `agent→read_tools→store` request "find_user_id_by_name_zip"; 2 `agent→read_tools→store` request "get_order_details"; 3 `agent→read_tools→store` request "get_product_details"; 4 `agent→escalation` event "budget hit at 6 turns".

## Step 7: `recap` (recap)

- **short:** Recap
- **title:** The agent you can leave running
- **body:**
  1. "An explicit graph with typed state. Postgres checkpoints after every step, so a crash resumes the thread instead of redoing the task. Idempotency keys on writes, so the resume is safe. An approval interrupt before every write. A step budget and an error cap that end in a handoff."
  2. "On {n} τ-bench retail tasks, single-shot: wrong writes went from {wrong_write_rate@graph_baseline} to {wrong_write_rate@hitl_budget}, and cost is {cost_per_1k_usd@hitl_budget} per 1,000 tasks. Twelve tasks is a small sample. Rate differences under {diag:wilson_halfwidth@hitl_budget} are noise. Trust the structure and the token counts, not the decimals."
- **callout:** none
- **changes:** none
- **measurement:** `hitl_budget`, n = 12
- **scene (full system):** all ten entities. `customer` idle, `llm` active, `agent` active (badge "≤ 12 turns"), `read_tools` active, `gate` active, `write_tools` active, `store` idle, `ckpt` active, `reviewer` idle, `escalation` idle. Links: union of steps 4 and 5. Flows: 0 `customer→agent` "brief"; 1 `agent→ckpt` event "checkpoint"; 2 `agent→read_tools→store` "read"; 3 `agent→gate` "write call"; 4 `gate→reviewer` event "interrupt()"; 5 `reviewer→gate` response "approved"; 6 `gate→write_tools→store` "write"; 7 `agent→customer` response "reply". Group `graph` = agent, read_tools, gate, write_tools.

---

## Contract checks for this storyboard

- 7 steps; chapters problem, problem, technique, technique, technique, tradeoff, recap → L5 holds (first is problem, last is recap, at least one technique).
- `in_production` on steps 3 and 5 (L15).
- No self-loops; loops are repeated flows on the single `both` link (e.g. `agent↔read_tools`), sequenced by `order`. One link per entity pair (L8). Every flow hop has a link in that step's scene (L9).
- Ids reused across steps keep their kind (L16). Labels ≤ 24, sublabels ≤ 32, link/flow labels ≤ 32, badges ≤ 24 chars after interpolation (`build_lesson` asserts lengths before constructing models, so a long formatted value fails tests rather than export).
- Every code block ≤ 40 lines (L21). All 7 steps have non-null metrics, so all 7 carry `measurement` (L22).
