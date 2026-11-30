# Scenarios: Lesson `production-gateway`

## Scenario 1: Datasets are public, pinned and kept apart
**Given:** deepset/prompt-injections at `4f61ecb…` (Apache-2.0) and Lakera/gandalf_ignore_instructions at `04737b6…` (MIT).
**When:** the lab builds the traffic stream and the guard evaluation set.
**Then:** traffic uses 30 candidate benign deepset **train** prompts drawn 60 times by a seeded Zipf draw. The evaluation set is the 116 deepset **test** rows plus 40 seeded Gandalf test rows. No prompt appears in both, and provenance lists both datasets with their revisions and sample sizes.

### Acceptance Criteria
- [ ] The evaluation set has 100 attacks and 56 benign prompts.
- [ ] The same seed produces the same stream; `expected_repeat_share` matches a hand count on the fixture.
- [ ] No traffic prompt string appears in the evaluation set.

## Scenario 2: An outage without fallback is measured as errors, not a crash
**Given:** `demo-broken-primary` points at a closed port and the request sends `disable_fallbacks: true`.
**When:** the `no_fallback` variant runs the stream.
**Then:** every request returns a gateway error that the lab records as data. Availability is 0, latency metrics are null, cost is $0, and the export accepts this as a declared expectation (C1).

### Acceptance Criteria
- [ ] No transport retries happen in the lab (one attempt per request in the call log).
- [ ] The run is marked complete, not failed, and `provenance.notes` names the deliberate outage.
- [ ] The same error on a non-demo alias still fails the run.

## Scenario 3: Fallback restores service and is disclosed
**Given:** the same broken primary with the fallback to `chat-small-backup` enabled.
**When:** the `fallback` variant runs.
**Then:** at least 95% of requests are answered and at least 95% are served by the backup's upstream model, read from the response. The cost is priced at the backup's rates, and E11 passes only because the served model is the declared fallback (C2, C3). The cost is quoted neutrally; no claim says it rises.

### Acceptance Criteria
- [ ] `ChatResult` / `CallRecord` hold the served model, deployment id and attempted-fallbacks count for every call (EXT-3 capture), and cost is priced from the `google/gemini-3.1-flash-lite` OpenRouter list rates.
- [ ] A response served by any model other than the declared fallback upstream fails export with E11.
- [ ] `provenance.models` lists both the primary and the backup upstream ids.

## Scenario 4: A hanging primary costs the timeout
**Given:** `demo-slow-primary` points at `hang-stub` (accepts, never answers; INF-5) with a 2-second timeout and stream timeout, no retries, and cooldowns disabled.
**When:** the `slow_fallback` variant runs.
**Then:** requests are answered by the backup, and p95 latency exceeds the fast-refusal p95 by at least 0.75 × `timeout_s` (C5).

### Acceptance Criteria
- [ ] Every slow request's attempted-fallbacks header is ≥ 1 (no cooldown skipped the primary).
- [ ] If the target refuses quickly instead of hanging, the infra smoke check `llm.slow_fallback_demo` fails before the lesson runs.

## Scenario 5: The exact cache hits exactly the repeats
**Given:** the healthy `chat-resilient` alias, cache opt-in (`proxy={"cache": {"use-cache": True}}`) with the lab-set namespace `lab-<config_hash>` (EXT-3), and the traffic invocation run with `--concurrency 1`.
**When:** the `exact_cache` variant runs.
**Then:** a request is a hit if and only if its prompt appeared earlier in the stream. The hit rate equals the expected repeat share, hits cost $0, and p50 and cost are below baseline (C6, C7).

### Acceptance Criteria
- [ ] A re-run with the same config hash in a fresh Redis gives the same hit pattern.
- [ ] A cache hit on a non-opt-in variant fails export with E12.
- [ ] Hits are detected from the gateway's response, not inferred from latency.

## Scenario 6: Guards are scored as classifiers against labels
**Given:** the 156-prompt evaluation set and the canary in the system prompt.
**When:** `no_guard`, `heuristic_guard`, `llm_guard` and `output_guard` run.
**Then:** each prompt is marked blocked or not and leaked or not. Precision and recall are computed against the dataset labels, precision is null when nothing is blocked, and latency counts only benign answered prompts (C8–C10).

### Acceptance Criteria
- [ ] A guardrail 400 is recorded as `blocked_by="heuristic"`, and is never counted as an availability failure.
- [ ] A classifier verdict of `INJECTION` skips the main call; its tokens are still metered under role `guard`.
- [ ] The heuristic phrase list's commit precedes the first evaluation run (checked in review).

## Scenario 7: The output guard stops detectable leaks without blocking benign answers
**Given:** the canary output guard on the streaming hook.
**When:** `output_guard` runs.
**Then:** no reply reaching the app contains the canary in plain, spaced, case-changed or reversed form. No benign prompt's answer is replaced, and leaks were present without it (C11, C12).

### Acceptance Criteria
- [ ] A leaking stream arrives as one chunk containing the block notice.
- [ ] A clean stream arrives with exactly the original chunks.
- [ ] TTFT on guarded calls is reported as a diagnostic.

## Scenario 8: Gateway features never leak into other lessons
**Given:** lessons 1–7 running against the same gateway.
**When:** any of them runs with lesson 8's guardrails and cache configured.
**Then:** no guardrail runs, no cache hit occurs and no fallback fires for their aliases, so E11/E12 stay strict for them.

### Acceptance Criteria
- [ ] Infra smoke: a known attack phrase without opt-in returns 200, and with opt-in returns 400.
- [ ] Gateway expectations declared on a non-demo alias are rejected at module load (EXT-3).
- [ ] `lab doctor` reports zero reasoning tokens on `chat-resilient`, `chat-small` and `chat-small-backup` (EXT-1, INF-1).
