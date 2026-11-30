# Scenarios: Lab Framework

> Ticked: covered by an offline test in `lab/tests` (2026-11-30). Unticked: no test yet, or needs a live run with the provider key.

Actors: the **author** (runs the lab locally), **CI**, and a **lesson planner** (adds a lesson on top of the framework). "Toy lesson" is the minimal 3-step test lesson shipped with the framework tests.

## Scenario 1: The author sees what lessons exist and their state
**Given:** The lab has two registered lessons; one has cached runs for all its variants, the other has none.
**When:** The author lists lessons.
**Then:** Each lesson shows its catalog status, its variants, the default sample size, how many samples are cached per variant for the current configuration, and whether the exported file is up to date.

### Acceptance Criteria
- [x] A lesson registered in the lab but missing from the catalog is reported as an error.
- [ ] A variant whose code changed since its cached run shows as "stale".

## Scenario 2: The author checks the environment before having an API key
**Given:** No gateway key and no Langfuse keys are configured.
**When:** The author runs the environment check.
**Then:** Gateway, Langfuse and pgvector checks report "skipped (not configured)"; config files, pricing coverage of configured models and dataset pins are still verified. The command succeeds.

### Acceptance Criteria
- [x] With the gateway up, each model alias is resolved to its upstream model (`chat-small` → `deepseek-v4.1-flash`, `embed` → `bge-m3`, …) and an alias whose upstream differs from `models.toml` fails the check.
- [ ] Capability probes (streaming usage, strict JSON schema, tool calling, seed) run only when the author asks for them; their estimated cost is shown first and their actual cost lands in the spend ledger.
- [ ] An alias with no price in the pricing table fails the check with the missing model named.

## Scenario 3: The author estimates cost before running
**Given:** Lesson 1 with 8 steps over 7 variants, 100 samples, the 2026-11-30 OpenCode prices in the pricing table, and US$ 1.20 already spent in the ledger.
**When:** The author asks for an estimate.
**Then:** They see estimated tokens and USD per variant and in total (with the safety factor applied), compared with the per-run cap (US$ 0.50) and with what is left of the US$ 5.00 total (US$ 3.80), and how many samples are already cached.

### Acceptance Criteria
- [x] Estimate makes no LLM calls.
- [ ] Cached samples are excluded from the estimate.
- [x] Asking for list prices also shows what the run would cost once the temporary discount ends.

## Scenario 4: The author runs a lesson for real
**Given:** Gateway and Langfuse are configured; lesson 1's dataset is fetched and pinned.
**When:** The author runs lesson 1 with the default sample.
**Then:** Each variant is measured over the same 100 samples, work is interleaved across variants, every sample's calls (tokens, TTFT, latency, model) and scores are cached on disk, and each sample appears in Langfuse as a trace tagged with lesson and variant and grouped by run.

### Acceptance Criteria
- [x] Running the same command again makes zero LLM calls.
- [x] Raising the sample from 50 to 100 only measures the 50 new samples; the first 50 are the same samples as before.
- [ ] Every paid call of the run (warmup included) is in the committed spend ledger, and the ledger change does not make the next run "dirty".
- [x] Changing a variant's prompt version measures that variant again and leaves the others cached.
- [ ] Tracing failures (Langfuse down) do not fail the run.

## Scenario 5: The budget guard stops an expensive run
**Given:** The per-run cap is the default US$ 0.50 and the estimate is US$ 1.40.
**When:** The author starts the run.
**Then:** The run is refused before any call, showing the estimate and the cap.

### Acceptance Criteria
- [x] If the estimate passes but observed costs after the first 5 samples project above the cap, the run stops early and says so.
- [x] If actual spend reaches the cap, no new calls start, completed samples stay cached, the run is marked aborted and can be resumed with a higher per-run cap.
- [x] The token limit applies even when the models are free.

## Scenario 5b: The project-wide US$ 5 cap holds across lessons
**Given:** The spend ledger already totals US$ 4.80 from earlier lessons; the author raises the per-run cap to US$ 1.00 for a lesson estimated at US$ 0.45.
**When:** The author starts the run.
**Then:** The run is refused before any call, naming the total cap: only US$ 0.20 is left.

### Acceptance Criteria
- [x] A per-run cap flag can never lift the total cap; only a reviewed config change can.
- [x] A run that starts within the total but would cross it mid-run stops new calls before crossing it, and the ledger shows the final total ≤ US$ 5.00 plus at most the cost of calls already in flight.
- [x] Pruning the run cache does not change the ledger total.

## Scenario 6: Flaky provider calls do not distort the numbers
**Given:** The provider returns rate-limit errors on 10% of first attempts and one sample times out on every attempt.
**When:** The run completes.
**Then:** Retried calls succeed; time spent waiting on failed attempts is not counted in latency; the timed-out sample is excluded from metrics and counted in the transport error rate shown by the report.

### Acceptance Criteria
- [x] A transport error rate above 5% (after at least 20 samples) aborts the run.
- [x] A validate-and-retry variant's own retry IS counted in latency, tokens and LLM calls.

## Scenario 7: The author reviews numbers before writing the narrative
**Given:** All variants of lesson 1 are cached (one pass per sample, 100 samples).
**When:** The author opens the report.
**Then:** They see each variant's metrics with confidence intervals, error and timeout rates, prompt-cache share, judge overhead, and a warning for adjacent steps whose difference is within noise.

### Acceptance Criteria
- [x] p95 over fewer than 20 samples is flagged.
- [x] A cost that deviates more than 10% from the gateway's own cost figure is flagged.

## Scenario 8: The author exports a lesson with no network
**Given:** All variants referenced by lesson 1's steps have complete live runs from the same clean commit; the network is off.
**When:** The author exports lesson 1.
**Then:** `lessons/structured-outputs-tool-calling.json` is written in canonical form, passes the contract check, carries `placeholder: false`, the run date, the lab commit, the upstream model names by role (e.g. generator `deepseek-v4.1-flash`, embedder `bge-m3`, never an alias such as `chat-small`), the dataset with license, URL, pinned revision and sample size, and each measured step names its variant and sample size.

### Acceptance Criteria
- [x] Exporting twice from the same cache produces byte-identical files.
- [x] `trace_url` is set on measured steps only when a public https Langfuse URL is configured; otherwise it is null.
- [x] `--check-only` reports issues without writing.

## Scenario 9: Export refuses numbers that were not measured
**Given:** A lesson's narrative module types `0.12` for a step metric, but the measured value for that step's variant is `0.118` (n = 100).
**When:** The author exports.
**Then:** Export fails naming the step, metric, typed value and measured value. Nothing is written.

### Acceptance Criteria
- [ ] A narrative that builds its own provenance instead of using the measured one is refused.
- [x] A step whose variant has no cached run for the current configuration is refused with "run it first".

## Scenario 10: Export refuses a narrative the data no longer supports
**Given:** The narrative says "JSON mode lowers parse failures", backed by a claim, and a new run shows JSON mode did not lower them.
**When:** The author exports.
**Then:** Export fails naming the claim; the author must revise the narrative.

### Acceptance Criteria
- [x] Runs from different lab commits are refused unless explicitly allowed, and the override is noted in provenance.
- [x] A run made from a dirty working tree cannot produce `placeholder: false`.
- [x] A variant with any crashed sample blocks export.

## Scenario 11: Offline and fake data never pass as real numbers
**Given:** No API key yet; the toy lesson (or lesson 1) runs in fake mode, or lesson 1 runs from recorded cassettes.
**When:** The author exports.
**Then:** The file validates and carries `placeholder: true`, so the site shows its "illustrative numbers" banner.

### Acceptance Criteria
- [x] A replay run that requests a call with no recorded cassette fails instead of calling the network.
- [x] Publishing a placeholder lesson is refused.

## Scenario 12: The author publishes a lesson
**Given:** Lesson 1 is exported with real data.
**When:** The author publishes it.
**Then:** Its catalog entry becomes `ready`, the catalog is written in canonical form, and the contract check passes.

### Acceptance Criteria
- [x] If the contract check fails after the change, the catalog is restored to its previous content and the command fails.
- [x] Unpublishing sets the entry back to `coming_soon`.

## Scenario 13: Datasets are public, pinned and attributed
**Given:** Lesson 1 declares BFCL v3 at a pinned revision with license Apache-2.0.
**When:** The author fetches datasets.
**Then:** Files are downloaded once into the cache, their checksums are recorded in the committed lock file, and the license is recorded for provenance.

### Acceptance Criteria
- [x] A gated or private dataset is refused.
- [x] A declared license that differs from the source metadata is an error unless an override with a reason is set.
- [x] A cached file whose checksum differs from the lock file is an error.

## Scenario 14: CI proves everything without network or secrets
**Given:** A pull request touching `lab/`.
**When:** CI runs the lab check.
**Then:** Linters, type checks and all tests pass with network sockets disabled and no secrets, including a test that each registered lesson builds a contract-valid lesson from its recorded results.

### Acceptance Criteria
- [x] Any test that tries to open a network socket fails.
- [x] Database-backed tests are skipped, not failed, when no database is reachable.

## Scenario 15: A lesson planner adds a new lesson
**Given:** The framework and lesson 1 exist.
**When:** A planner creates a new lesson package with a dataset source, variants, a pure scoring function, metric specs, claims and a narrative builder, and registers it.
**Then:** `lab list` shows it, `lab run --fake --sample 3` works end to end, and the per-lesson test template passes once recorded results exist.

### Acceptance Criteria
- [ ] A lesson using LangChain/LangGraph or a Ragas judge has every model call metered and traced through the same gateway, with judge cost reported separately.
- [ ] Switching rerank from the gateway to the direct reranker path is a config change, with no lesson code change.
- [x] A measured call served by a fallback model or from the gateway cache blocks export, unless the variant declares that gateway feature (lesson 8), in which case the fallback or cache hit is recorded as data.
