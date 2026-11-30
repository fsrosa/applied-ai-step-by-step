# Scenarios: Lab framework extensions for lessons 1–9

## Scenario 1: A reasoning model cannot slip into a measured run (EXT-1)
**Given:** `chat-small` is declared `reasoning = "off"` in `models.toml`, and the gateway deployment has the provider's reasoning switch set off.
**When:** the operator runs `lab doctor`.
**Then:** the probe call reports zero reasoning tokens and the check passes. If the provider ignores the switch, the check fails and names the alias and the token count before any lesson spends money.

### Acceptance Criteria
- [ ] A recorded response with `reasoning_tokens: 37` fails the probe.
- [ ] `lab report` warns when a measured variant shows reasoning tokens on an "off" alias.

## Scenario 2: The cache opt-in actually reaches the gateway (EXT-2, EXT-3)
**Given:** lesson 8's `exact_cache` variant opts into the cache.
**When:** a request is sent.
**Then:** the body carries `cache` at the top level, with the lab's namespace `lab-<config_hash>`. A hit is priced at $0, and a hit on any other variant fails the export with E12.

### Acceptance Criteria
- [ ] The respx-captured body has `cache` at the top level and the reasoning switch, if lab-side, inside `extra_body`.
- [ ] A variant-supplied namespace is rejected.

## Scenario 3: A fallback is accepted only to the declared backup (EXT-3)
**Given:** a variant declares `fallback_to = {"chat-small-backup"}`.
**When:** a covered call is served by `google/gemini-3.1-flash-lite` with `x-litellm-attempted-fallbacks: 1`.
**Then:** E11 passes, the call is priced at the Gemini OpenRouter list rates, and `provenance.notes` carries the variant's disclosure. Served by any other model, or without the header, the export fails with E11.

### Acceptance Criteria
- [ ] A classifier call on `chat-small` inside the same variant stays strict.
- [ ] Declaring expectations for a call to `chat-small` is a config error.

## Scenario 4: An outage is recorded as data, not as a broken run (EXT-4)
**Given:** `demo-broken-primary` refuses connections, and the variant declares `errors_as_data`.
**When:** 60 requests run through `ctx.try_chat`.
**Then:** each request is one attempt, recorded as a connection error with zero cost. All samples are `ok`, availability is 0, and E5 does not fire.

### Acceptance Criteria
- [ ] A guardrail 400 comes back as `kind="guardrail"`.
- [ ] The same refused connection through `ctx.chat` in another lesson is still retried and counted by E5.

## Scenario 5: Two populations, two datasets, honest sample sizes (EXT-5)
**Given:** lesson 8 declares traffic (60) and guard-evaluation (156) strata from two HF datasets.
**When:** the run completes and the lesson exports.
**Then:** traffic variants report n = 60 and guard variants n = 156. Provenance lists both datasets with their own licence, revision and sample size, and `--sample 5` runs the first 5 of each stratum.

### Acceptance Criteria
- [ ] A guard variant never receives a traffic sample.
- [ ] Lesson 9's arXiv source is fetched at most once every 3 s with the lab User-Agent and locked by sha256.

## Scenario 6: A slice is verified like a variant (EXT-6)
**Given:** lesson 7 declares slice `supervisor_one` = `supervisor` restricted to `one_domain`.
**When:** the lesson exports.
**Then:** step 5's chips equal metrics recomputed over the parent's one-domain records, `measurement.sample_size` is 12, E7 passes, and no extra gateway call was made.

### Acceptance Criteria
- [ ] A slice id equal to a variant id fails at module load.

## Scenario 7: Run-scoped resources are always closed (EXT-7)
**Given:** lesson 7's lifespan opens four MCP stdio servers.
**When:** the run completes, aborts on budget, or a sample crashes.
**Then:** every server process has exited when `lab run` returns.

### Acceptance Criteria
- [ ] No child process survives a budget abort (process list checked in the test).

## Scenario 8: The estimate tells the truth about caching and prepare (EXT-9, EXT-10)
**Given:** lesson 6 declares an 80% cached-prefix share, and the last probe measured 82%.
**When:** the operator runs `lab estimate`.
**Then:** cached tokens are priced at the cached rate, prepare spend has its own line, and no warning is printed. With a measured 50%, the estimate warns that the assumed share is higher than measured.

### Acceptance Criteria
- [ ] Lesson 6 at n = 12 passes the pre-run guard with caching declared, and is refused without it.

## Scenario 9: Retrieval latency and generations nest under the right span (EXT-11)
**Given:** a lesson 2 variant wraps retrieval in `ctx.stage("retrieval")`, and lesson 5 wraps classification in `ctx.stage("classify")`.
**When:** a sample runs live.
**Then:** the record holds the stage duration. In Langfuse, the gateway generation for the classifier call is a child of the `classify` span, not of the sample root.

### Acceptance Criteria
- [ ] `stage_latency_p("retrieval", 50)` equals a hand-computed median on a fixture.
- [ ] `traceparent` returns to the root after the stage exits.

## Scenario 10: Judge time never inflates a latency chip (EXT-12)
**Given:** a lesson 9 variant answers, then grades the answer with Ragas inside `ctx.unmeasured()`.
**When:** the sample completes.
**Then:** `wall_ms` excludes the judge time, the judge spend is in the ledger as `judge`, and `cost_per_1k` excludes it.

### Acceptance Criteria
- [ ] A generator call inside the block raises.

## Scenario 11: "Top 100" really means 100 (EXT-13)
**Given:** a pgvector collection created with `exact=True` and 6,081 rows.
**When:** a lesson searches with `k=100` and a `where` filter.
**Then:** exactly `min(100, matching rows)` rows come back, in exact cosine order.

### Acceptance Criteria
- [ ] The same query on an HNSW collection with default `ef_search` returns ≤ 40 rows (the test documents the hazard).

## Scenario 12: Docling runs once, while the rest of the stack is down (EXT-14)
**Given:** `make ocr-up` stopped Langfuse and TEI and started docling-serve.
**When:** the operator runs `lab convert capstone-document-qa`, then `make ocr-down` and `lab run capstone-document-qa`.
**Then:** every PDF is converted once and cached. The run reads conversions from the cache without Docling, and provenance names the converter engine and version.

### Acceptance Criteria
- [ ] `lab run` with a missing conversion and no Docling fails fast, naming `lab convert`.

## Scenario 13: Tracing off really is off, and sampling is decided up front (EXT-15, EXT-16)
**Given:** lesson 5 variants with tracing off, on, and sampled at 25%.
**When:** they run and enrichment reads Langfuse back.
**Then:** the off variant sends no `traceparent` and has no traces. The sampled variant's traced share is the deterministic share of its trace ids. The export uses the cached enrichment and fails with E13 if it is missing.

### Acceptance Criteria
- [ ] `lab export` makes no network call.

## Scenario 14: Prompt versions are created once (EXT-17)
**Given:** prompt v1 is already registered with the same text.
**When:** `prepare` runs again.
**Then:** no new version is created, and the variant receives the existing `PromptRef`.

### Acceptance Criteria
- [ ] The in-memory registry passes the same contract test as the Langfuse adapter.

## Scenario 15: Editing helper code marks old runs stale (EXT-20)
**Given:** cached records for lesson 7.
**When:** an MCP server module changes and nobody bumps a variant `version`.
**Then:** `lab export` raises E2 (run stale) for every variant of the lesson.

### Acceptance Criteria
- [ ] Files outside the lesson package count only when listed in `source_paths`.

## Scenario 16: Every live call is a Go session, and a spent allowance stops the run cleanly (EXT-24)
**Given:** a live run against OpenCode Go and a fake gateway that returns Go's usage-limit 429 after 10 calls.
**When:** `lab run` executes at 14:00 UTC on a weekday, then again at 07:00 UTC.
**Then:** every request carries `x-opencode-session` for its sample. After the 429 the run stops without retrying and keeps the 10 records, and the rerun resumes from them. The 07:00 run refuses to start without `--force`.

### Acceptance Criteria
- [ ] Cassette replay matches with a different session id.
- [ ] `lab doctor` shows `opencode.usage` with the remaining window share, or `skipped` without a key.
