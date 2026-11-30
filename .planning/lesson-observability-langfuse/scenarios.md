# Scenarios: Lesson `observability-langfuse`

## Scenario 1: Gateway-only logging shows calls, not requests
**Given:** The triage app runs classifier prompt v2 with no app instrumentation; LiteLLM's Langfuse callback is on.
**When:** 200 Banking77 messages are processed and Langfuse has ingested everything.
**Then:** Langfuse holds one standalone trace per model call and no request trace. Step 1 shows "Requests traced" 0% and `—` for both span chips.

### Acceptance Criteria
- [ ] Enrichment finds zero complete traces for `v2_gateway_only` (claim C1).
- [ ] Span p50 aggregators return `null` when no complete trace exists (unit test).
- [ ] The app sends no `traceparent` in this variant (fake-gateway test).

## Scenario 2: One trace per request with nested gateway generations
**Given:** The app opens stages `classify`, `validate`, `draft` under the per-request root span (`ctx.stage`, EXT-11), the same tree the snippet builds with `@observe`.
**When:** The same messages are processed.
**Then:** Each request has one trace. The gateway's generations appear under `classify` and `draft` with model, tokens and cost. Step 2 shows the span breakdown and names the slow step.

### Acceptance Criteria
- [ ] `summarize_trace` marks a recorded real trace complete, and marks traces with a missing span or standalone generations incomplete.
- [ ] Claims C2 and C3 hold, or the prose is revised before export.
- [ ] A manual check in the Langfuse UI matches the span tree in `narrative.md`.
- [ ] Each gateway generation's parent is its stage span, not the root (EXT-11 `traceparent` scoping).

## Scenario 3: Cost per trace matches the provider's prices
**Given:** LiteLLM `model_info` carries the `deepseek-v4.1-flash` prices from `pricing.toml`.
**When:** Enrichment sums generation costs per trace.
**Then:** The mean relative deviation from the lab's own request cost is ≤ 10% (claim C9). Step 3 quotes the deviation and the classifier's share of cost.

### Acceptance Criteria
- [ ] With gateway prices removed (test fixture), C9 fails and export blocks.
- [ ] The cost-share computation is unit-tested on a recorded trace.

## Scenario 4: Generations are linked to prompt versions
**Given:** `prepare` registered classifier v1 and v2 and drafter v1 in Langfuse, idempotently.
**When:** `v2_managed` fetches version 2 and processes the messages.
**Then:** About every generation shows the prompt name and version in Langfuse. Step 4 shows "Prompt-linked calls" near 100% and quotes a real `reasoning` field.

### Acceptance Criteria
- [ ] Running `prepare` twice creates no new prompt versions (fake registry test + one live check).
- [ ] Claim C4 holds.
- [ ] The prompt-link mechanism (native via gateway metadata, or app-created generations) is recorded in `provenance.notes`.

## Scenario 5: Rolling back the prompt version fixes latency and cost
**Given:** Traces filtered by classifier version 2 point to the classify span.
**When:** `v1_managed` uses version 1 (the rollback).
**Then:** Classify span p50, p95 and cost per 1k go down. Intent accuracy is shown for both versions without a verdict.

### Acceptance Criteria
- [ ] Claims C5, C6 and C7 hold.
- [ ] No claim on intent accuracy; the prose quotes both values.
- [ ] The step's code shows the label workflow, and `provenance.notes` explains the version pinning.

## Scenario 6: Sampling keeps a quarter of traces, deterministically
**Given:** The sample rate is 0.25 and trace ids are deterministic per sample.
**When:** `v1_sampled_25` runs.
**Then:** About 25% of requests are fully traced (claim C8). Span medians are computed from sampled traces only. Step 6 reports whether the gateway honoured the sampling decision.

### Acceptance Criteria
- [ ] `is_sampled` gives the same decision for the same id, and ≈ 25% over 10k ids.
- [ ] `orphan_generation_share` is measured and drives the generated sentence.

## Scenario 7: Export is offline and reproducible
**Given:** Runs and enrichment results are cached.
**When:** `lab export observability-langfuse` runs without network.
**Then:** It reads only cached records and enrichment. Two exports produce identical bytes. A variant without enrichment blocks export (E13).

### Acceptance Criteria
- [ ] Integration test with fake tracer + fake `TraceReader`.
- [ ] `make contract-check` passes on the exported file.

## Scenario 8: The run stays within budget
**Given:** `LAB_MAX_USD=0.50`; `deepseek-v4.1-flash` at 0.15 / 0.003 / 0.60 per 1M (OpenCode Go list).
**When:** `lab estimate observability-langfuse` runs.
**Then:** Estimate × 1.5 ≤ $0.50 at n = 200 (≈ $0.27), and the actual spend is ≤ $0.50.

### Acceptance Criteria
- [ ] Doctor confirms reasoning off on `chat-small` and Langfuse auth before the run.
- [ ] If the estimate × 1.5 exceeds $0.50 (price rise or a 2× window), n is reduced to 150 before the run.
