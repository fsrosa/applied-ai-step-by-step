# Scenarios: Lesson `structured-outputs-tool-calling`

## Scenario 1: A reader steps through the lesson and every number is measured
**Given:** `lessons/structured-outputs-tool-calling.json` was exported from a complete live run on 100 BFCL v3 questions from a clean tree.
**When:** The reader opens the lesson and moves from "Prompt & pray" to "Recap".
**Then:** Each step shows the seven chips. Every value equals the lab's measurement for that step's variant. The provenance shows BFCL v3 (Apache-2.0, pinned revision), sample size 100, the upstream model ids `deepseek-v4.1-flash` and `qwen3-embedding-8b`, and `placeholder: false`.

### Acceptance Criteria
- [ ] `lab export` reports no E1–E12 issue; the file passes `lesson-contract check`.
- [ ] A hand-edited step metric makes `lab export --check-only` fail with E7.
- [ ] Provenance dataset entry carries `revision = 61fc0608cfd831fcfbbaa676ebdfef0ed963eeda` and `license = Apache-2.0`.

## Scenario 2: Scenes quote real BFCL questions, not an analogy
**Given:** The sampled records include `simple_61` (diabetes prediction) and `multiple_2` (capital of Brazil), or the fallback selector picked other real sampled rows.
**When:** The reader watches the flows in steps 1–7.
**Then:** The question payload is the dataset text. Model output payloads are truncated copies of recorded outputs for that question. Function names in labels are real BFCL names.

### Acceptance Criteria
- [ ] Every flow `payload` is ≤ 120 chars and is a substring (after truncation) of a recorded record field or of the dataset row.
- [ ] No scene mentions flights or any invented domain.

## Scenario 3: Prompt-only output fails to parse
**Given:** The `prompt_only` variant ran on the sample.
**When:** A response contains a code fence or a preamble.
**Then:** The record keeps the raw text, `parsed = false`, and the failure counts in "Parse failures". The step 1 scene shows a real failing response and its error class.

### Acceptance Criteria
- [ ] Scoring unit test: a fenced JSON answer counts as a parse failure for `prompt_only` (no cleanup).
- [ ] Claim C1 holds on the recorded results.

## Scenario 4: An enum violation is caught and fixed by one retry
**Given:** In `validate_retry`, the model answers `simple_61` (or another enum question) with a value outside the declared enum.
**When:** The validator rejects it.
**Then:** The app sends one retry carrying the validator's message verbatim. The retry and its cost appear in "LLM calls / request" and latency. A second failure is recorded as a schema violation, with no third attempt.

### Acceptance Criteria
- [ ] Validator unit tests on real BFCL specs: enum, integer-as-string, missing required, unknown key, unknown function name.
- [ ] Retry prompt contains the exact validator message (test on a fake gateway).
- [ ] Claims C3 and C4 hold.

## Scenario 5: Strict schema support is reported honestly
**Given:** `lab doctor` probed `chat-small` for `json_schema` strict acceptance and enforcement.
**When:** The `strict_validated` variant runs.
**Then:** If the provider rejects or does not enforce the schema, the record says so and step 4 uses its alternate wording. The lesson never claims enforcement that was not observed.

### Acceptance Criteria
- [ ] Doctor probe result is stored in the run manifest diagnostics and quoted in `provenance.notes`.
- [ ] Claim C5 holds, or the plan is revised before export.

## Scenario 6: Tool calling uses stub results and says so
**Given:** BFCL `simple`/`multiple` functions are not executable.
**When:** The tool variants run.
**Then:** The executor returns a fixed stub. Correctness is judged on the first validated tool call. Step 5 prose and callout state that results are stubs.

### Acceptance Criteria
- [ ] Stub result string is a constant in `tools.py` and appears in cassettes.
- [ ] `success_rate` for tool variants ignores the final text answer (unit test).

## Scenario 7: A bigger toolset costs more per request; the shortlist recovers it
**Given:** The same questions are run with 5, 48 and shortlisted-6 tools; the 48-tool set is a superset of the 5-tool set.
**When:** The reader moves through steps 5–7.
**Then:** Tokens and cost per 1k rise sharply at 48 tools and fall with the shortlist. Accuracy changes are stated neutrally, and the shortlist hit rate is shown as the ceiling on correctness.

### Acceptance Criteria
- [ ] Distractor tests: deterministic per seed, no own-name duplicates, nested 5 ⊂ 48, mangled names collision-free.
- [ ] Claims C6, C7, C8 hold.
- [ ] No claim is made on accuracy differences between tool counts.

## Scenario 8: The run stays within budget
**Given:** `LAB_MAX_USD=0.50`, OpenCode Go list prices in `pricing.toml` (`deepseek-v4.1-flash` 0.15 / 0.003 / 0.60, `qwen3-embedding-8b` 0.01 per 1M).
**When:** `lab estimate structured-outputs-tool-calling` runs.
**Then:** The estimate × 1.5 is ≤ $0.50 at n = 100, or the operator lowers n (n = 80) before `lab run`.

### Acceptance Criteria
- [ ] Estimate printed per variant; total ≤ $0.33 before the safety factor.
- [ ] Actual spend recorded in the manifest is ≤ $0.50.
- [ ] Doctor confirms reasoning tokens are 0 on `chat-small` before the run.

## Scenario 9: Offline replay works without a key
**Given:** Cassettes for ≤ 5 samples per variant are committed.
**When:** `lab run structured-outputs-tool-calling --offline --sample 5` runs in CI with sockets disabled.
**Then:** It completes with zero network calls. The export is marked `placeholder: true` and is not publishable.

### Acceptance Criteria
- [ ] CI `make lab-check` passes with the lesson's tests.
- [ ] `lab publish` refuses the placeholder export.
