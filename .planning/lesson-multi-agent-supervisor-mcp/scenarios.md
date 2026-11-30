# Scenarios: Lesson `multi-agent-supervisor-mcp`

## Scenario 1: Travel tasks come from public MultiWOZ goals
**Given:** MultiWOZ pinned at commit `fe0c8e6…`, MIT license confirmed by the source.
**When:** the lab loads the lesson dataset.
**Then:** eligible test goals (restaurant, hotel, attraction, train; one or two domains; no failure branches) become first-person requests, labelled one-domain or two-domain, and the sample has 12 of each.

### Acceptance Criteria
- [ ] Eligible counts at the pin are 110 one-domain and 369 two-domain.
- [ ] The request for goal `MUL1598` reads as a first-person request with no HTML.
- [ ] The same 24 tasks are used by every variant.

## Scenario 2: One agent with in-process tools sets the baseline
**Given:** the 10 domain tools as plain functions.
**When:** the single in-process agent runs on the sample.
**Then:** each task ends with a reply and a trace of tool calls. Success, model calls, tool calls, tokens, latency, tool time and cost are reported, and handoffs are 0.

### Acceptance Criteria
- [ ] A booking for the wrong day fails that domain and the task.
- [ ] A reply missing a requested phone number fails the task even if the booking is right.
- [ ] A train arriving after the requested time fails the train domain.

## Scenario 3: The same agent over MCP servers
**Given:** four stdio MCP servers built with the official SDK, one persistent session per server.
**When:** the MCP agent runs.
**Then:** the model receives the same tool names and schemas as in-process, and tool calls go over JSON-RPC. Median tool time is higher than in-process (claim C1).

### Acceptance Criteria
- [ ] A test proves MCP tool schemas equal the in-process schemas.
- [ ] Servers are started once per run, not once per call (process count stays at 4 during a run).
- [ ] Shutting down the run closes all four server processes.

## Scenario 4: Supervisor with specialist workers
**Given:** a supervisor with four handoff tools and four workers bound to their own MCP servers.
**When:** a two-domain task arrives.
**Then:** the supervisor delegates to both workers, each worker books in its domain, and the supervisor writes one reply with both references. Handoffs and all model calls are counted.

### Acceptance Criteria
- [ ] A worker cannot call another domain's tools.
- [ ] Model calls and tokens include supervisor and worker calls (claims C3, C4).
- [ ] Worker and supervisor turn budgets stop runaway loops without crashing the run.

## Scenario 5: The coordination tax on one-domain tasks
**Given:** the completed single-agent and supervisor runs.
**When:** the lesson shows the one-domain slice of each.
**Then:** both steps use the same 12 tasks. The supervisor slice shows more model calls and higher cost (claim C5). The success comparison is worded as "inside the noise" when the intervals overlap.

### Acceptance Criteria
- [ ] Slice numbers come from the parent runs; no extra model calls are made.
- [ ] Each slice step's sample size shows 12.

## Scenario 6: Triage router keeps the supervisor for multi-domain tasks
**Given:** a structured triage call in front of the workers and the supervisor.
**When:** a one-domain task arrives.
**Then:** it goes directly to that worker, which answers. A two-domain task goes to the supervisor. The routed variant costs less than supervisor-always (claim C6), and the misroute rate is reported.

### Acceptance Criteria
- [ ] A misrouted task is still scored on the outcome, not on the route.
- [ ] Triage output that fails the schema is counted as a misroute and falls back to the supervisor.

## Scenario 7: Honest export
**Given:** live, complete runs from a clean tree within US$0.50.
**When:** the lesson is exported.
**Then:** the file validates, all chip values equal measured variant or slice values, provenance lists MultiWOZ 2.1 (MIT, commit, n=24), the generator's upstream model id, the pricing version and the request-rewrite note.

### Acceptance Criteria
- [ ] Any failed claim blocks export, and the narrative is revised, never the numbers.
- [ ] Editing an MCP server without a version bump is flagged as stale.
