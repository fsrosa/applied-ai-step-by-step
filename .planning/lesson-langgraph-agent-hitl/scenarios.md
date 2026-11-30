# Scenarios: Lesson `langgraph-agent-hitl`

## Scenario 1: Tasks load from the pinned public benchmark without running its code
**Given:** the τ-bench repository pinned at commit `59a200c…` and its MIT license confirmed by the source.
**When:** the lab fetches and loads the lesson dataset.
**Then:** 115 retail test tasks are parsed from source text, the eligible ones (at least one write, no human transfer) are listed with a stratum, and nothing from the download is imported or executed.

### Acceptance Criteria
- [ ] Task count, ids (`retail-test-NNN`) and strata are stable across two loads.
- [ ] A task file containing any construct outside the whitelist is refused with a clear error.
- [ ] The dataset lock records the commit and the sha256 of every file used; a changed file fails verification.

## Scenario 2: Baseline agent shows the risk of unreviewed writes
**Given:** 12 sampled tasks and the baseline graph with no approval and no checkpointer.
**When:** the baseline variant runs live.
**Then:** each task ends with a reply, a final store state and a list of executed writes. The lesson reports tasks solved, wrong writes, tool calls, tokens, latency and cost for that variant.

### Acceptance Criteria
- [ ] A task whose executed exchange used a different replacement item counts as a wrong write and as unsolved.
- [ ] A task that hits the recursion limit is recorded as a budget stop, not as a lab crash.
- [ ] Each task gets a fresh store copy; no task sees another task's writes.

## Scenario 3: A crash after a write, recovered by restarting
**Given:** the crash injector armed to fire right after the first committed write.
**When:** the restart variant runs.
**Then:** the second attempt starts a new thread against the already-changed store. Tokens per task include both attempts.

### Acceptance Criteria
- [ ] The crash fires at most once per task, and only after a write tool returned successfully.
- [ ] A task where the agent never writes completes without a crash and is flagged `crashed=false`.
- [ ] Tokens per task for the restart variant are higher than the baseline (claim C1); export fails if not.

## Scenario 4: The same crash, recovered by resuming from a checkpoint
**Given:** the Postgres checkpointer on the lab database and idempotent write tools.
**When:** the resume variant runs and the crash fires.
**Then:** the run continues on the same thread from the last saved step. The replayed write returns its stored result without changing the store again.

### Acceptance Criteria
- [ ] The resumed store state equals the state an uninterrupted run would have produced from the same tool calls (one effective write).
- [ ] At least one replayed write is absorbed across the sample (claim C4).
- [ ] Checkpoint tables live in the lesson's own schema and are removed by the lab's cache prune for this lesson.
- [ ] Offline test: crash, reopen the saver from disk, resume, same outcome.

## Scenario 5: A human approves or rejects every write
**Given:** the approval gate and the scripted reviewer.
**When:** the agent proposes a write that does not match the customer's request.
**Then:** the graph pauses, the reviewer rejects with a fixed reason, the agent receives the rejection as a tool result, and the store is unchanged. When the agent proposes a matching write, the reviewer approves and the write executes.

### Acceptance Criteria
- [ ] Reads never pause.
- [ ] No unapproved write ever reaches the store (wrong writes 0%, claim C5).
- [ ] Rejections per task are reported. If they are 0 across the sample, export fails (claim C6) and the narrative must be revised.
- [ ] The lesson text states that the reviewer is scripted from the expected actions and is an upper bound on a real reviewer.

## Scenario 6: Runaway loops end in a handoff
**Given:** a budget of 12 turns and a cap of 3 consecutive tool errors.
**When:** a task keeps calling a failing tool or exceeds 12 turns.
**Then:** the run goes to the give-up path, which transfers the case to the human queue with a deterministic summary. The task counts as a budget stop.

### Acceptance Criteria
- [ ] No task makes more than 12 model-requested tool calls (claim C7).
- [ ] A successful tool call resets the error counter.
- [ ] The summary names the authenticated user and the orders touched, without an extra LLM call.

## Scenario 7: Tightening the budget trades success for cost
**Given:** a budget of 6 turns.
**When:** the tight-budget variant runs on the same 12 tasks.
**Then:** cost per 1,000 tasks is lower and more tasks are handed off than at 12 turns (claim C8). The success change is worded as "inside the noise" when the intervals overlap.

### Acceptance Criteria
- [ ] If the budget gate drops this variant, the lesson exports with 6 steps and still validates.

## Scenario 8: The exported lesson replays honestly
**Given:** complete live runs for all variants from a clean tree.
**When:** `lab export langgraph-agent-hitl` runs.
**Then:** `lessons/langgraph-agent-hitl.json` validates against the contract, every chip value equals the measured value of its variant, prose numbers come from results, and provenance lists τ-bench (MIT, commit pin, n=12), the generator's upstream model id, the pricing version and the single-shot note.

### Acceptance Criteria
- [ ] The lab's export checks report no issues, and the contract check passes on the written file.
- [ ] `placeholder=false` only for live, clean, complete runs.
- [ ] Total live spend for the lesson ≤ US$0.50 (budget guard log attached to the run manifest).
