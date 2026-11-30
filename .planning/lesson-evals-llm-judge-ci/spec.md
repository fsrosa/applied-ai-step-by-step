---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Lesson `evals-llm-judge-ci`

Title (catalog): **Evals: from dataset to regression in CI**. Track: Foundations. Level: intermediate. Reading time: 12 min.

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins), `.planning/lesson-contract/spec.md`, `contract/src/lesson_contract/{models,authoring}.py`, `.planning/lab/spec.md` §4–§6, `.planning/infra/spec.md`, `.planning/lab-extensions/spec.md` (EXT ids), `.planning/infra-extensions/spec.md` (INF ids). Storyboard: `narrative.md`.

## 1. Summary & Goals

A team changes a summarization prompt to make output "more engaging". It looks better on three examples and ships. The lesson builds what should have stopped it, measuring each piece:

1. A labeled dataset: news articles with machine summaries rated by expert annotators for factual consistency.
2. An LLM judge (`judge` alias, a different model family from the generator). It starts naive, then becomes an off-the-shelf DeepEval metric, then a rubric aligned with the human definition.
3. **Calibration**: how often each judge agrees with the human labels, how many unfaithful summaries it catches, how many faithful ones it flags, and what it costs.
4. A **regression gate**: a paired comparison between a baseline prompt and a candidate prompt on the same articles, with a tolerance and a significance test. It blocks the "engaging" prompt and passes a rerun of the baseline (A/A).

The problem it tells: **eyeballing outputs does not catch regressions, and an LLM judge you have not calibrated is just a second opinion**. The judge has to be measured against humans before its verdicts can gate a merge.

Goals:
- Calibration numbers come from judging summaries that carry public human labels. Gate numbers come from judging our own generated summaries with the calibrated judge.
- The gate is a pure, unit-tested function. In this repo it runs in CI on **recorded** verdicts (no secrets, no spend). The lesson says so plainly, and shows the live-CI wiring as a code snippet.
- Fits **US$ 0.50** including all judge calls (§6).

Library choice (decisions.md: "DeepEval allowed in lesson 4 for the CI regression story"): **DeepEval** (`FaithfulnessMetric`, `GEval`). It is pytest-native and ships both metric styles the lesson compares. Ragas stays with the RAG lessons.

## 2. Dataset

| Field | Value |
|---|---|
| Name | SummEval (Fabbri et al., 2021), MTEB copy |
| URL | https://huggingface.co/datasets/mteb/summeval |
| License | **MIT**. HF card `license: mit` (verified 2026-11-30, `gated: false`). Upstream https://github.com/Yale-LILY/SummEval is MIT (GitHub license API, verified 2026-11-30). Source articles come from the CNN/DailyMail test set (`abisee/cnn_dailymail`, card Apache-2.0); attribution notes both. |
| Revision pin | `bfc121155064afa2d81b5505682ffc0d96f4334c` |
| File | `data/test-00000-of-00001-35901af5f6649399.parquet` (100 rows) |
| Columns | `id`, `text` (article), `machine_summaries` (16), `human_summaries` (11), `relevance`, `coherence`, `fluency`, `consistency` (per machine summary: mean of 3 expert ratings, 1–5) |
| Subset string | `"83 articles with both a clearly consistent and a clearly inconsistent machine summary"` |
| Sample size | **n = 83 articles** (all eligible; `stratify=False`), i.e. **166 labeled summaries** for calibration and 83 generated summaries per system-under-test run |
| Redistributable | `True` (MIT), fixtures and cassettes ≤ 5 articles + `ATTRIBUTION.md` naming SummEval and CNN/DailyMail (decisions: cassettes may include SummEval text) |

Measured on the pinned file (1,600 machine summaries): expert mean consistency is exactly 5.0 for 81.6%, ≥ 4.5 for 86.7%, and ≤ 3.0 for 9.6% (154 summaries). 83 of the 100 articles have at least one summary ≤ 3.0, and all 100 have at least one at 5.0. Articles average 359 words (~480 tokens); machine summaries ~86 tokens.

**Human label rule** (fixed a priori, pure in `dataset.py`):
- *faithful* = expert mean consistency **== 5.0** (all three experts gave 5).
- *unfaithful* = expert mean consistency **≤ 3.0**.
- Ambiguous summaries in between are excluded (8.7% of all machine summaries).
- Accepted in decisions and **disclosed** in step 2's prose and in `provenance.notes`: the cut separates clear cases, so the calibration numbers describe clear-cut summaries, not borderline ones.

Per article, one faithful and one unfaithful summary are picked with a seeded choice keyed by article id. The pair design makes the calibration set balanced (83/83) and controls for article difficulty.

Quirk: SummEval machine summaries are lowercased and tokenized (`"donald sterling , nba team last year ."`). Every judge prompt says to ignore casing, spacing and tokenization artifacts, and to judge facts only. Generated summaries are normal text.

Scene anchor: `cnn-test-404f859482d47c127868964a9a39d1a7645dd2e9` (Donald Sterling / V. Stiviano, $2.6 million in gifts). Its lowest-consistency summary (expert mean 1.0) is *"sterling says he is the former female companion who has lost the ."*, a clear fact swap. It is used for calibration scenes if sampled (all 83 are, n = all).

## 3. Variants (one per measured step)

Roles: `judge` → alias `judge` (`gpt-6-luna`). `generator` → alias `chat-small` (`deepseek-v4.1-flash`). `temperature=0` for both, including the A/A rerun (decisions). Reasoning is off per gateway deployment (INF-1), and `lab doctor` asserts zero reasoning tokens on both aliases (EXT-1). Judge outputs use `response_format` strict JSON Schema (`gpt-6-luna` lists `tools.strict: true`).

The DeepEval model adapter `GatewayDeepEvalModel(DeepEvalBaseLLM)` implements `generate`/`a_generate(prompt, schema)` over `ctx.chat_model("judge")` with `with_structured_output(schema, method="json_schema")`. Every DeepEval call therefore goes through the metered gateway: it is costed, traced and replayable. DeepEval runs with `eval_mode="llm"` (never the hosted "Jev"/System One modes), `DEEPEVAL_TELEMETRY_OPT_OUT=1`, and no DeepEval cache. The adapter reports no logprobs, so G-Eval uses its raw integer score without logprob weighting (decisions). The step 4 prose says so.

| # | Variant id | Ver | What it does | Calls / sample |
|---|---|---|---|---|
| 1 | — (step 1 is unmeasured) | | | |
| 2 | `judge_naive` | 1 | For each of the article's 2 labeled summaries: one call. *"Is this summary faithful to the article? Return {\"faithful\": true or false}."* Article + summary, nothing else. | 2 judge |
| 3 | `judge_faithfulness` | 1 | DeepEval `FaithfulnessMetric(threshold=1.0, include_reason=False, eval_mode="llm")` with `actual_output=summary`, `retrieval_context=[article]`. It extracts truths, extracts claims, then classifies claim vs truths. Unfaithful iff score < 1.0. | ~6 judge (3 per item) |
| 4 | `judge_rubric` | 1 | DeepEval `GEval(name="Consistency")`. `criteria` = the SummEval consistency definition (*"factual alignment between the summary and the source; penalize summaries that contain facts not supported by the source"*), explicit `evaluation_steps` (so no step-generation call), and a `rubric` that maps 0–10: 8–10 = every fact supported, 4–7 = at least one unsupported fact, 0–3 = a contradiction. Unfaithful iff normalized score < 0.8, which follows the rubric band and is not tuned on the data. | 2 judge |
| 5 | `sut_v1` | 1 | Generator writes a summary with **prompt v1**: *"Summarize the article in at most 3 sentences. Use only facts stated in the article."* Then `judge_rubric` (same template and version, recorded in params as `judge: "judge_rubric@1"`) judges it. | 1 gen + 1 judge |
| 6 | `sut_v2` | 1 | **Prompt v2 (the regression)**: *"Write an engaging 3-sentence summary of the article for a newsletter. Add brief background so readers understand why it matters."* Same judge. | 1 gen + 1 judge |
| 7 | `sut_v1_rerun` | 1 | Identical to `sut_v1` with `params={"replicate": 2}` (new config hash): an independent generation and judgment, used for the A/A test. | 1 gen + 1 judge |
| 8 | (recap) reuses `sut_v1` | | | |

Output models: `JudgeOutput(items: list[{summary_id, label: "faithful" | "unfaithful", verdict_unfaithful: bool | None, score: float | None, error: str | None}])` and `SutOutput(summary: str, verdict_unfaithful: bool | None, score: float | None, error)`. A judge call that fails to return the schema is recorded as `verdict = None`: excluded from rates and counted in diagnostics `judge_error_rate`, never coerced to pass or fail.

### 3.1 Regression gate (pure, `gate.py`)

`gate(baseline: Sequence[SampleRecord], candidate: Sequence[SampleRecord], tolerance=0.05, alpha=0.05) -> GateResult`:
- Pair by `sample_id`. Drop pairs with any `None` verdict (count reported).
- `pass_rate(x)` = share judged faithful. `drop = pass_rate(base) − pass_rate(cand)`.
- Discordant pairs: `b` = base faithful & cand unfaithful, `c` = base unfaithful & cand faithful.
- One-sided exact McNemar: `p = P(X ≥ b)` with `X ~ Binomial(b + c, 0.5)` (`p = 1` if `b + c = 0`).
- **FAIL iff `drop > tolerance` and `p < alpha`**, else PASS.
- `GateResult(status, drop, b, c, p_value, n_pairs, n_dropped)`.
- `min_detectable_drop(base_rate, n, alpha, power=0.8)`: a pure approximation for prose ("at n = 83 the gate can reliably see drops of about X points"), documented as an approximation.

The gate is cross-variant, so its result appears in prose, badges and claims (computed in `build_lesson` from `results`), not as a chip (§4 note).

## 4. Metrics (`MetricDef`s, chip order)

A variant whose records lack a metric's score keys yields `null` for that metric (aggregator returns `None`). So calibration chips show `—` on system-under-test steps and vice versa. Step 1 is all-null and has no `measurement`.

| id | label | format | prec | unit | better | Computation (custom `MetricSpec.aggregate` over `ok` records) |
|---|---|---|---|---|---|---|
| `catch_rate` | Unfaithful caught | percent | 0 | null | up | Σ items with `label=unfaithful ∧ verdict_unfaithful=True` / Σ items with `label=unfaithful ∧ verdict≠None`. Calibration variants only. |
| `false_alarm_rate` | False alarms | percent | 0 | null | down | Σ `label=faithful ∧ verdict_unfaithful=True` / Σ `label=faithful ∧ verdict≠None`. Calibration only. |
| `faithful_rate` | Faithful summaries | percent | 0 | null | up | Share of generated summaries the judge passes (`verdict_unfaithful=False`). SUT variants only. |
| `judge_calls_per_item` | Judge calls / item | decimal | 1 | calls | down | Σ judge-role calls / Σ judged items. |
| `judge_cost_per_1k_usd` | Judge cost / 1k items | usd | 2 | null | down | Σ judge-role cost / Σ judged items × 1000 (pricing table). |
| `gen_cost_per_1k_usd` | Summary cost / 1k | usd | 2 | null | down | `cost_per_1k(roles=("generator",))`. SUT only. |

Diagnostics (prose and `lab report`, not chips): agreement = (caught + correct passes) / items, Cohen's κ (can be negative, so the contract cannot hold it as a chip; rule L17 forbids values < 0), Wilson intervals, `judge_error_rate`, mean summary length in words, gate results, min detectable drop.

## 5. Claims

| id | Prose statement | `holds(results)` |
|---|---|---|
| C1 | The rubric judge catches more unfaithful summaries than the naive judge | `judge_rubric.catch_rate > judge_naive.catch_rate` |
| C2 | The off-the-shelf metric makes ~3× more judge calls | `judge_faithfulness.judge_calls_per_item >= 2.5 * judge_rubric.judge_calls_per_item` |
| C3 | …and costs more per item | `judge_faithfulness.judge_cost_per_1k_usd > judge_rubric.judge_cost_per_1k_usd` |
| C4 | Contradiction-only checking misses unsupported additions that humans penalise | `judge_rubric.catch_rate > judge_faithfulness.catch_rate` |
| C5 | The engaging prompt lowers faithfulness | `sut_v2.faithful_rate < sut_v1.faithful_rate` |
| C6 | The gate blocks v2 | `gate(sut_v1, sut_v2).status == "fail"` |
| C7 | The gate passes an A/A rerun | `gate(sut_v1, sut_v1_rerun).status == "pass"` |
| C8 | v2 summaries cost more to generate | `sut_v2.gen_cost_per_1k_usd > sut_v1.gen_cost_per_1k_usd` |

C1, C4 and C5 are the lesson's hypotheses. If any fails, export blocks (E6), and steps 2–4 and 6 are rewritten around what was measured (for example "the off-the-shelf metric was good enough, at 3× the cost"). False-alarm rates are quoted neutrally; there is no claim on them.

## 6. Cost estimate

Prices (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models`, 2026-11-30, `pricing.toml` version `2026-11-30-go`, USD per 1M tokens): `gpt-6-luna` input 0.10, cached 0.01, output 0.50 (≤ 272K context). `deepseek-v4.1-flash` 0.15 / 0.003 / 0.60. Costs are at list price (decisions: "Cost metric"); runs avoid Go's 2× windows (weekdays 01–04 and 06–10 UTC).

Token assumptions: article ~480 tokens, SummEval summary ~86, generated summary ~90 (v1) or ~130 (v2), judge templates 80–500 tokens. DeepEval faithfulness template sizes are estimated from its default templates and must be checked with a 1-sample live run (todo).

| Variant | Calls | Input tok | Output tok | USD |
|---|---|---|---|---|
| `judge_naive` | 166 | 108 k | 2 k | 0.012 |
| `judge_faithfulness` | ~498 | 372 k | 103 k | 0.089 |
| `judge_rubric` | 166 | 158 k | 20 k | 0.026 |
| `sut_v1` | 83 + 83 | 45 k gen + 83 k judge | 7.5 k + 10 k | 0.024 |
| `sut_v2` | 83 + 83 | 45 k + 86 k | 10.8 k + 10 k | 0.027 |
| `sut_v1_rerun` | 83 + 83 | 45 k + 83 k | 7.5 k + 10 k | 0.024 |
| **Total** | ~1,245 | ~1.03 M | ~0.18 M | **≈ $0.21** |

**With the 1.5× safety factor: ≈ $0.31 < $0.50.** Judge calls are about 75% of the spend: they are measurement overhead (lab §5.2), counted in the budget and shown in the `judge_cost_per_1k_usd` chip. Reasoning is off (`reasoning_effort: none` on every chat deployment, INF-1); if the doctor probe ever finds reasoning tokens on `judge`, the run stops before spending (EXT-1), so the estimate holds.

## 7. Lesson-specific resources

- `GatewayDeepEvalModel` (lesson-local adapter: only this lesson uses DeepEval; lesson 9 uses Ragas).
- Judge templates: `templates.py` (naive prompt, GEval criteria, steps and rubric). They are versioned by the variant `version`, and `sut_*` params embed `judge_rubric@<version>`.
- Prompts v1 and v2 for the system under test: `prompts.py`, with a plain-text diff rendered for step 6.
- Gate fixture for CI: `lab/tests/fixtures/results/evals-llm-judge-ci/gate_verdicts.json`, holding `{variant: {sample_id: verdict_unfaithful}}` for `sut_v1`, `sut_v2` and `sut_v1_rerun` from the published run. It has ids and booleans only (no article text). Written by a helper after the live run.
- No database, no vector store.

## 8. Layered Architecture Plan (Inside-Out)

Package `lab/src/lab/lessons/evals_llm_judge_ci/`.

- **Layer 1 (pure)**: `dataset.py` (`parse_rows(parquet_table) -> list[ArticleSample]`, `label_of(consistency_mean) -> "faithful" | "unfaithful" | None`, `pick_pair(sample, seed)`); `gate.py` (§3.1); `scoring.py` (`score(sample, output) -> Scores` with counts: `unf_total`, `unf_caught`, `fa_total`, `fa_flagged`, `items`, `faithful`); `metrics.py` (6 custom `MetricSpec`s); `stats.py` (lesson-local κ and agreement; reuses `lab.domain.stats.wilson_interval`); `narrative.py` (`build_lesson`, `CLAIMS`, scenes).
- **Layer 2**: `variants.py` (6 variants); `deepeval_model.py` (`GatewayDeepEvalModel`); `__init__.py` `LESSON = LessonModule(id="evals-llm-judge-ci", roles=frozenset({"judge", "generator"}), dataset=SOURCE, default_sample=83, sample_seed=20261130, stratify=False, ...)`.
- **Layer 3**: none new (`HuggingFaceFiles` reads the parquet; `pyarrow` comes from EXT-21 core).
- **Layer 4**: registry entry. CI gate test `lab/tests/lessons/evals_llm_judge_ci/test_regression_gate.py` runs `gate()` on the committed fixture inside `make lab-check` (`.github/workflows/lab.yml`).

## 9. Change requests

Contract: **none**. Six metrics; all-null step 1 without `measurement` is valid (L22). Negative-valued statistics (κ, signed deltas) are kept out of chips because L17 requires values ≥ 0. No change requested: prose carries them.

Lab framework (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:** EXT-24 (OpenCode Go session header and quota stop), EXT-1 (reasoning probe; was CR-L2) and EXT-21 (core `pyarrow`; `eval` extra `deepeval==4.3.6`; was CR-L4).
- **Non-blocking:** EXT-19 (`fmt_diag` for κ, agreement and mean words).
- **No change:**
  - CR-L5: the adapter stays lesson-local.
  - CR-L6: count scores. `ScoreValue = float | bool | None`, so ints are stored as floats. `test_count_scores_round_trip_through_the_result_store` is added in this lesson.
  - CR-L1: `pinned_sample_ids` is rejected; n = all 83, so the anchor is always sampled.

Infra: INF-1 (reasoning off on `judge` and `chat-small`).

## 10. Files Impacted

- **Create**: `lab/src/lab/lessons/evals_llm_judge_ci/{__init__,dataset,templates,prompts,gate,scoring,stats,metrics,deepeval_model,variants,narrative}.py`; `lab/tests/lessons/evals_llm_judge_ci/{test_dataset,test_gate,test_scoring,test_metrics,test_deepeval_model,test_narrative,test_regression_gate}.py`; `lab/tests/fixtures/datasets/evals-llm-judge-ci/{summeval_5.jsonl,ATTRIBUTION.md}`; `lab/tests/fixtures/cassettes/evals-llm-judge-ci/*`; `lab/tests/fixtures/results/evals-llm-judge-ci/{records/*.jsonl,gate_verdicts.json}`.
- **Modify**: `lab/src/lab/lessons/__init__.py`, (`eval` extra comes from EXT-21), `lab/datasets.lock.toml`, `lessons/evals-llm-judge-ci.json` (export only), `lessons/catalog.json` (publish only).

## 11. Testing & Verification Strategy

- **Unit (business language)**:
  - Label rule: 5.0 is faithful; 3.0 and 1.0 are unfaithful; 4.67 and 3.33 are excluded.
  - Pairing is deterministic per seed and article id.
  - Gate, on hand-built pairs: a 10-point drop with b = 9, c = 1 fails. A 3-point drop passes (below tolerance). A 10-point drop with b = 6, c = 4 passes (not significant). Identical verdicts pass with p = 1. None verdicts are dropped and counted.
  - Aggregates: catch rate excludes None verdicts; judge cost per 1k divides by items, not samples; count scores round-trip through the result store as floats.
  - Each claim is true on the recorded fixture and false on a tampered copy.
- **Adapter**: `GatewayDeepEvalModel` on `FakeGateway` returns schema instances for each DeepEval template call. A run with a socket guard proves no network call leaves outside the gateway, so DeepEval never calls OpenAI or Jev directly.
- **Narrative**: `build_lesson(recorded results)` validates (L4/L5/L15/L21/L22), E7 clean, and every payload comes from records or dataset rows.
- **CI gate**: `test_regression_gate.py` asserts that `sut_v2` fails and `sut_v1_rerun` passes on `gate_verdicts.json`. This is the lesson's "regression in CI", running in the existing lab workflow.
- **Live (manual)**: `lab doctor`, then a 1-article live run of `judge_faithfulness` to confirm the call count and template token sizes, then `lab estimate` ≤ $0.33, the full run, `lab report`, and `lab export`.

## 12. Resolved questions (wave 2 review)

1. **Q1 Judge reasoning:** decisions plus INF-1/EXT-1. Reasoning is switched off per gateway deployment (the parameter is found in infra pre-flight P1), and `lab doctor` asserts zero reasoning tokens before any spend.
2. **Q2 Binarization:** decisions. Keep 5.0 vs ≤ 3.0 and disclose it.
3. **Q3 Article text in cassettes:** decisions. Allowed (MIT, mteb/summeval), ≤ 5 articles with attribution.
4. **Q4 A/A temperature:** decisions. Rerun at temperature 0; the prose says the A/A measures provider and judge nondeterminism.
5. **Q5 GEval logprobs:** decisions. No logprob weighting; raw integer score, recorded in diagnostics and stated in step 4.
