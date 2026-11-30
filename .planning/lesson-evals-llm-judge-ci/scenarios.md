# Scenarios: Lesson `evals-llm-judge-ci`

## Scenario 1: Calibration uses only clear human labels
**Given:** SummEval at the pinned revision (100 articles, 16 machine summaries each, 3 expert consistency ratings per summary).
**When:** The lesson's dataset loader builds samples.
**Then:** Only the 83 articles with at least one unanimous-5.0 summary and one summary averaging ≤ 3.0 are kept. Each contributes exactly one summary of each label, picked deterministically. Ambiguous summaries are never used for calibration.

### Acceptance Criteria
- [ ] Label rule unit tests: 5.0 faithful, 3.0 and 1.0 unfaithful, 4.67 and 3.33 excluded.
- [ ] Loader on the pinned file yields 83 samples / 166 labeled items (integration test on the cached file, skipped offline).
- [ ] Pair choice is stable across runs with the same seed.

## Scenario 2: The reader sees each judge's catch rate and false alarms
**Given:** The three judge variants ran on the 166 labeled summaries through the `judge` alias.
**When:** The reader steps through "Naive judge", "Off-the-shelf" and "Rubric judge".
**Then:** Each step shows "Unfaithful caught", "False alarms", "Judge calls / item" and "Judge cost / 1k items" for that judge. System-under-test chips show `—`.

### Acceptance Criteria
- [ ] Aggregators exclude `None` verdicts and divide judge cost by items, not articles.
- [ ] Claims C1–C4 hold on the published run, or the prose was revised before export.
- [ ] A judge call that returns malformed output is recorded as `None` and counted in `judge_error_rate`.

## Scenario 3: DeepEval never bypasses the gateway
**Given:** DeepEval `FaithfulnessMetric` and `GEval` are configured with `GatewayDeepEvalModel`, `eval_mode="llm"` and telemetry opt-out.
**When:** The judge variants run.
**Then:** Every judge call is a metered `CallRecord` with role `judge`. No request goes to OpenAI, the DeepEval cloud or a hosted "Jev" model.

### Acceptance Criteria
- [ ] Socket-guarded test: a judge run on the fake gateway opens no outbound connection.
- [ ] Call counts per item match the DeepEval pipeline (3 for faithfulness without reason, 1 for GEval with explicit steps).

## Scenario 4: A prompt change that lowers faithfulness is blocked
**Given:** The baseline (prompt v1) verdicts on all 83 articles are stored. The candidate prompt v2 asks for engaging summaries with background.
**When:** The candidate is evaluated with the same frozen judge and the gate compares the runs article by article.
**Then:** The gate reports the drop, the discordant counts and the McNemar p-value, and its status is "fail". Step 6 shows the gate in red and quotes a real failing summary.

### Acceptance Criteria
- [ ] Gate unit tests: large significant drop fails; drop below tolerance passes; non-significant drop passes; identical runs pass with p = 1; `None` verdicts dropped and counted.
- [ ] Claims C5, C6 and C8 hold.
- [ ] The failing-summary callout is taken from a recorded `sut_v2` output.

## Scenario 5: An unchanged prompt passes the gate
**Given:** `sut_v1_rerun` repeats the baseline with a different config hash.
**When:** The gate compares it with `sut_v1`.
**Then:** The status is "pass". Step 7 explains the noise floor and the minimum detectable drop at n = 83.

### Acceptance Criteria
- [ ] Claim C7 holds.
- [ ] `min_detectable_drop` unit-tested against a known binomial power case.

## Scenario 6: The regression gate runs in CI without secrets
**Given:** `gate_verdicts.json` (ids and booleans only) was written from the published run.
**When:** `make lab-check` runs in GitHub Actions with sockets disabled.
**Then:** `test_regression_gate.py` asserts that v2 fails and the A/A rerun passes. Step 6 says plainly that this repo's CI replays recorded verdicts.

### Acceptance Criteria
- [ ] The test runs in `.github/workflows/lab.yml` with no API key.
- [ ] The fixture contains no article or summary text.

## Scenario 7: The lesson fits the budget including judge calls
**Given:** `LAB_MAX_USD=0.50`; `pricing.toml` carries `gpt-6-luna` (0.10 / 0.01 / 0.50) and `deepseek-v4.1-flash` (0.15 / 0.003 / 0.60), the OpenCode Go list prices.
**When:** `lab estimate evals-llm-judge-ci` runs after a 1-article calibration of DeepEval's template sizes.
**Then:** The estimate × 1.5 is ≤ $0.50. The manifest's actual spend, judge included, is ≤ $0.50.

### Acceptance Criteria
- [ ] Doctor confirms reasoning tokens ≈ 0 on `judge` and `chat-small`.
- [ ] `lab report` shows the judge share of spend.

## Scenario 8: Unmeasured first step renders honestly
**Given:** Step 1 has no variant.
**When:** The reader opens the lesson.
**Then:** All chips show `—` and the step has no measurement line. The contract accepts it (L22).

### Acceptance Criteria
- [ ] `build_lesson` emits step 1 with all-null metrics and `measurement = null`; the contract check passes.
