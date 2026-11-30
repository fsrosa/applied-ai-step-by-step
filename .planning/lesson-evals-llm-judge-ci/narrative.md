# Narrative: Evals, from dataset to regression in CI

Storyboard for `narrative.py::build_lesson`. Same interpolation conventions as lesson 1:

- `{v.m}` is `lab.authoring.fmt_metric(results, v, m)`.
- `{diag.v.key}` is a diagnostic or a pure computation over `results.variants[v].records`, formatted with `lab.authoring.fmt_diag` (EXT-19) or `format_value`.
- `{gate.a_b.field}` is `gate(records(a), records(b))` (spec §3.1), e.g. `{gate.v1_v2.drop}`. Points (pp) are formatted as `format_value(drop, percent p0)` without the sign.
- `{ex.v.<selector>}` is a truncated real payload.
- `{n}` is 83 articles; `{items}` is 166 labeled summaries.

No number below is a result. Qualitative verbs only where claims C1–C8 back them.

## Lesson header

- **id** `evals-llm-judge-ci`, **title** "Evals: from dataset to regression in CI", **level** intermediate, **minutes** 12.
- **summary**: "A prompt change that looked better on three examples. Building the eval that catches it: labeled data, a calibrated LLM judge, and a paired regression gate in CI."
- **layout** 6 cols × 3 rows.
- **metrics**: Unfaithful caught, False alarms, Faithful summaries, Judge calls / item, Judge cost / 1k items, Summary cost / 1k.
- **goals**:
  1. "Why three good-looking examples prove nothing" → `vibe-check`
  2. "Measuring a judge against human labels" → `naive-judge`
  3. "When an off-the-shelf metric's definition is not yours" → `off-the-shelf`
  4. "A rubric aligned with the human definition" → `rubric-judge`
  5. "A paired regression gate that blocks the change" → `gate-catches`
  6. "Checking the gate against noise" → `noise-floor`

## Shared scene vocabulary (grid 6 × 3)

| id | kind | label | cell | steps |
|---|---|---|---|---|
| `dev` | human | Developer | 0,1 | 1 |
| `prompt` | document | Prompt v2 / v1 | 2,0 | 1, 5–8 |
| `summarizer` | llm | Summarizer | 2,1 | 1, 5–8 (sublabel `via LiteLLM`) |
| `samples` | document | 3 example outputs | 4,1 | 1 |
| `prod` | generic | Production | 5,1 | 1 |
| `humans` | human | Expert raters | 0,0 | 2–4 (exits at step 5) |
| `dataset` | dataset | SummEval | 0,1 | 2–8 (sublabel `{n} CNN/DM articles`) |
| `judge` | evaluator | Judge | 2,1 in 2–4, then **moves** to 4,1 in 5–8 | sublabel per step |
| `agreement` | validator | Agreement check | 2,0 in 2–4, then moves to 4,0 | |
| `gate` | generic | CI gate | 5,1 | 6–8 |
| `baseline` | database | Baseline verdicts | 5,2 | 6–8 |

`judge` and `agreement` keep their ids and kinds across steps. The site animates the move to the right in step 5 when the summarizer enters at (2,1), which shows the calibrated judge joining the pipeline.

Links per step range:
- Step 1: `dev-summarizer`, `prompt-summarizer` (none arrow, label `system prompt`), `summarizer-samples`, `samples-prod`.
- Steps 2–4: `dataset-judge` (label `article + summary`), `humans-agreement` (label `expert labels`), `judge-agreement` (label `verdicts`).
- Steps 5–8: `dataset-summarizer`, `prompt-summarizer`, `summarizer-judge`, `judge-agreement` (muted); from step 6 also `judge-gate` and `baseline-gate` (both).

Geometry check (wave 2): in steps 5–8, `humans-agreement` (0,0)→(4,0) would pass through `prompt` (2,0) and `dataset-judge` (0,1)→(4,1) through `summarizer` (2,1). Both would raise the `link_crosses_entity` warning. So `humans` exits at step 5 and `dataset-judge` is replaced by `dataset-summarizer` plus `summarizer-judge`. Every other link joins adjacent cells or crosses only empty cells.

---

## Step 1 — `vibe-check`

- **short** "Vibe check" · **chapter** problem · **variant** none (all metrics null, no `measurement`)
- **title** "Three good-looking examples are not an eval"
- **body**
  1. "A team summarizes news articles with a small model. Someone rewrites the prompt to make the summaries *\"engaging, with brief background so readers understand why it matters\"*. They try three articles, the new summaries read better, and the change ships."
  2. "Nothing measured whether the new summaries still say only what the article says. This lesson builds that measurement: a labeled dataset, a judge checked against human ratings, and a gate that runs on every prompt change."
- **callout** warning: "\"Reads better\" and \"is still true\" are different properties. Eyeballing measures the first."
- **changes**: update "Prompt v1 → v2 (engaging, adds background)"; add "Checked on 3 examples"
- **code**: none.
- **in_production**: none.
- **scene**: `dev` (0,1, active); `prompt` (2,0, label `Prompt v2`, status warning, badge `changed` warning); `summarizer` (2,1, active); `samples` (4,1, badge `looks good` good); `prod` (5,1, badge `shipped v2` neutral). Flows: 0 `try` dev→summarizer, label `3 articles`; 1 `out` summarizer→samples response; 2 `ship` samples→prod event, label `merge`.

## Step 2 — `naive-judge`

- **short** "Naive judge" · **chapter** technique · **variant** `judge_naive`
- **title** "An LLM judge is a measuring instrument. Measure it first"
- **body**
  1. "SummEval has 100 CNN/DailyMail articles, each with 16 machine summaries. Three expert annotators rated every summary for *consistency*: does it state only facts supported by the article? We keep the clear cases: summaries all three experts rated 5 (faithful) and summaries averaging 3 or less (unfaithful). For each of {n} articles we take one of each, {items} summaries in total."
  2. "The first judge is one line: *is this summary faithful to the article?*, run by a different model family than the generator. It catches **{judge_naive.catch_rate}** of the unfaithful summaries and wrongly flags {judge_naive.false_alarm_rate} of the faithful ones."
  3. "Those two numbers are what a judge is worth as a gate: the share of real problems it misses, and the share of good changes it would block."
- **callout** insight: "Report catch rate and false-alarm rate separately. On a skewed dataset, overall agreement can look high while the judge misses most failures."
- **changes**: add "SummEval: {items} expert-labeled summaries"; add "One-line judge, structured verdict"
- **code** (python, ~12 lines): the naive prompt + strict `{"faithful": bool}` schema, run over the labeled pairs, counting caught and false alarms.
- **metrics expected**: catch rate moderate (lenient judges say "yes"); low false alarms; 1.0 calls/item; cheapest judge.
- **scene**: `humans` (0,0, sublabel `3 raters, 1–5 consistency`); `dataset` (0,1, sublabel `{n} articles, {items} summaries`, active); `judge` (2,1, sublabel `one-line prompt`, active); `agreement` (2,0, active, badges `{judge_naive.catch_rate} caught` and `{judge_naive.false_alarm_rate} false alarms`). Flows: 0 `pair` dataset→judge, payload = the anchor's unfaithful summary (`sterling says he is the former female companion…`); 1 `verdict` judge→agreement response, payload = the recorded verdict for that summary; 2 `labels` humans→agreement event, label `expert mean 1.0`. If the recorded verdict was "faithful", the flow kind is **error** (a miss); otherwise response.

## Step 3 — `off-the-shelf`

- **short** "Off-the-shelf" · **chapter** tradeoff · **variant** `judge_faithfulness`
- **title** "An off-the-shelf metric measures its own definition"
- **body**
  1. "DeepEval's `FaithfulnessMetric` breaks the check down: extract facts from the article, extract claims from the summary, classify each claim. That is {judge_faithfulness.judge_calls_per_item} judge calls per summary instead of one, and {judge_faithfulness.judge_cost_per_1k_usd} per 1,000 summaries."
  2. "It catches {judge_faithfulness.catch_rate} of the unfaithful summaries. The definition explains part of the gap: the metric counts a claim as faithful when it does not *contradict* the source. SummEval's annotators also penalized facts that are simply *not in* the source. A summary that adds outside background passes the metric and fails the humans."
- **callout** warning: "Read the metric's definition before trusting its number. Calibration against your own labels is how you find out it measures something else."
- **changes**: update "Judge → DeepEval FaithfulnessMetric"; update "1 → 3 judge calls per summary"
- **code** (python, ~15 lines): `FaithfulnessMetric(model=GatewayDeepEvalModel("judge"), threshold=1.0, include_reason=False)` with `LLMTestCase(actual_output=summary, retrieval_context=[article])`.
- **metrics expected**: calls ≈ 3 (C2), cost up (C3), catch rate below the rubric (C4, a hypothesis).
- **scene**: as step 2; `judge` sublabel `DeepEval Faithfulness`, badge `{judge_faithfulness.judge_calls_per_item} calls / item` (warning). `agreement` badges with this variant's rates. Flows: 0 pair; 1 `claims` judge→agreement response, payload = recorded verdict summary (e.g. `3 claims, 0 contradicted`) for an item labeled unfaithful that the metric passed (selector: `label=unfaithful ∧ verdict_unfaithful=False`), kind **error**; 2 labels.

## Step 4 — `rubric-judge`

- **short** "Rubric judge" · **chapter** technique · **variant** `judge_rubric`
- **title** "Align the judge with the human definition"
- **body**
  1. "G-Eval lets you state the criterion yourself. We give it SummEval's own definition of consistency, explicit evaluation steps (list the summary's facts, check each against the article, penalize anything unsupported) and a 0–10 rubric where 8 or more means every fact is supported. The pass threshold follows the rubric. It was not tuned on these labels."
  2. "One judge call per summary. Unfaithful caught: **{judge_rubric.catch_rate}** (naive judge: {judge_naive.catch_rate}, off-the-shelf: {judge_faithfulness.catch_rate}). False alarms: {judge_rubric.false_alarm_rate}. Cost: {judge_rubric.judge_cost_per_1k_usd} per 1,000 summaries."
  3. "This is the judge the gate will use. Its catch rate is also the gate's blind spot: about {diag.judge_rubric.miss_rate} of unfaithful summaries will still pass."
- **callout** tip: "Freeze the judge (model, prompt, rubric, threshold) and version it. Changing the judge changes every score, so treat it like a schema migration."
- **changes**: update "Judge → G-Eval with SummEval's definition"; add "Rubric 0–10, pass at 8"; update "3 → 1 judge call per summary"
- **code** (python, ~22 lines): `GEval(name="Consistency", criteria=..., evaluation_steps=[...], rubric=[Rubric(score_range=(0, 3), ...), ...], evaluation_params=[INPUT, ACTUAL_OUTPUT], model=GatewayDeepEvalModel("judge"))`.
- **in_production**:
  1. "On evaluation work for LLM features, the step that pays off most is a small human-labeled set drawn from real traffic, not a bigger synthetic one. A few hundred labeled cases show whether the judge agrees with the people who own the definition."
  2. "I keep the judge in a different model family from the generator and pin it like a dependency. When the judge model changes, the labeled set is re-run first, before any product metric is trusted again."
- **metrics expected**: catch rate highest of the three (C1, C4); calls 1.0; cost between naive and off-the-shelf.
- **scene**: as step 2; `judge` sublabel `G-Eval rubric`, status active, badge `calibrated` (good, only if C1 and C4 hold, which export guarantees). `agreement` badges with this variant's rates. Flows: pair → verdict (payload = the recorded rubric score for the anchor's unfaithful summary, e.g. `score 2/10: fact swap`) → labels.

## Step 5 — `baseline`

- **short** "Baseline" · **chapter** technique · **variant** `sut_v1`
- **title** "Score the current prompt on every article"
- **body**
  1. "Now the judge evaluates our own system. The summarizer runs prompt v1 (*\"at most 3 sentences, only facts stated in the article\"*) on all {n} articles, and the rubric judge scores each summary."
  2. "**{sut_v1.faithful_rate}** of summaries pass. Generation costs {sut_v1.gen_cost_per_1k_usd} per 1,000 summaries; judging them costs {sut_v1.judge_cost_per_1k_usd}. The per-article verdicts are stored as the baseline."
- **callout** insight: "The baseline is a set of paired verdicts, one per article, not a single average. Pairing is what lets a small set detect a regression."
- **changes**: add "Summarizer, prompt v1, all {n} articles"; update "Judge moves into the pipeline"; add "Baseline verdicts stored"
- **code** (python, ~12 lines): loop over articles: summarize with v1, `rubric.a_measure(LLMTestCase(input=article, actual_output=summary))`, store `{article_id: passed}`.
- **metrics expected**: faithful rate high; calibration chips `—`.
- **scene**: `humans` exits; `agreement` moves to (4,0), muted, badge `{judge_rubric.catch_rate} caught` (info); `prompt` (2,0, label `Prompt v1`, idle); `summarizer` enters (2,1, active); `judge` moves to (4,1), sublabel `G-Eval rubric`. Flows: 0 `article` dataset→summarizer, payload = the anchor article's first sentence; 1 `summary` summarizer→judge request, payload = the recorded v1 summary; 2 `score` judge→agreement event, label `passes` or `fails` from that record. The gate does not exist yet.

## Step 6 — `gate-catches`

- **short** "Gate catches it" · **chapter** technique · **variant** `sut_v2`
- **title** "The engaging prompt fails the gate"
- **body**
  1. "The same {n} articles, prompt v2. Faithful summaries go from {sut_v1.faithful_rate} to **{sut_v2.faithful_rate}**. Summaries also get longer: {diag.sut_v1.mean_words} → {diag.sut_v2.mean_words} words, and generation cost goes from {sut_v1.gen_cost_per_1k_usd} to {sut_v2.gen_cost_per_1k_usd} per 1,000."
  2. "The gate compares the two runs article by article. On {gate.v1_v2.b} articles the baseline passed and v2 failed; the reverse happened on {gate.v1_v2.c}. The drop of {gate.v1_v2.drop} points is above the 5-point tolerance, and an exact McNemar test gives p = {gate.v1_v2.p_value}. **The gate fails, and the pull request is blocked.**"
  3. "In this repo the gate runs in CI on the recorded verdicts of this run, so CI needs no API key and costs nothing. In a live pipeline the same function runs after the candidate is evaluated, under a spend cap."
- **callout** insight: "A typical failing v2 summary: {ex.sut_v2.faithful==False.summary}. Background that may well be true, but is not in the article."
  The callout text is assembled from a real record (≤ 1 sentence, truncated). If the selected record is not an addition-type failure, `build_lesson` uses the generic sentence without the second half.
- **changes**: update "Prompt v1 → v2"; add "Paired gate: tolerance 5 pt, McNemar p < 0.05"; add "Gate status: fail"
- **code** (yaml, ~22 lines): GitHub Actions job `eval-gate` triggered on `paths: ["prompts/**"]`. It runs `uv run lab run <lesson> --variant sut_candidate --max-usd 0.10` with `OPENCODE`-backed gateway secrets, then `uv run pytest tests/eval_gate.py`. A comment notes that in this repo the job replays recorded verdicts instead.
- **in_production**:
  1. "In pipelines I have built, prompt and model changes go through the same gate as code: a fixed eval set, a frozen judge, a paired comparison against the last accepted run, and a spend cap on the eval job. The gate's output is a diff of verdicts per case, so a reviewer can open the failing cases instead of arguing about an average."
- **metrics expected**: faithful rate down (C5); gen cost up (C8); judge cost per item similar to step 5.
- **scene**: `prompt` label `Prompt v2`, status warning, badge `changed`; `gate` enters (5,1, status **error**, badge `fail: −{gate.v1_v2.drop} pt` (bad), sublabel `McNemar, 5 pt`); `baseline` enters (5,2, sublabel `v1, {n} verdicts`). Flows: 0 `article` dataset→summarizer; 1 `summary` summarizer→judge (payload = a recorded failing v2 summary, truncated); 2 `verdicts` judge→gate **error**, label `{sut_v2.faithful_rate} faithful: blocked`; 2 (concurrent) `base` baseline→gate request, label `v1: {sut_v1.faithful_rate} faithful`.

## Step 7 — `noise-floor`

- **short** "Noise floor" · **chapter** tradeoff · **variant** `sut_v1_rerun`
- **title** "A gate that fires on noise gets ignored"
- **body**
  1. "Now rerun the baseline prompt unchanged. Generation and judging are not perfectly repeatable even at temperature 0, so some verdicts flip: {gate.v1_rerun.b} one way, {gate.v1_rerun.c} the other. Faithful summaries: {sut_v1_rerun.faithful_rate} vs {sut_v1.faithful_rate}. The gate passes (p = {gate.v1_rerun.p_value})."
  2. "The tolerance and the significance test are a tradeoff. With {n} articles, the gate can reliably see drops of about {diag.mde} points. Smaller regressions need more articles, and every article adds a generation and a judge call. This run's judge spend was {diag.judge_share} of the total."
- **callout** tip: "Run an A/A check whenever the judge, the dataset or the tolerance changes. If an unchanged prompt fails, the gate is miscalibrated."
- **changes**: add "A/A rerun of prompt v1"; add "Gate status: pass"
- **code** (python, ~24 lines): `gate()` from spec §3.1 (pairing, discordant counts, exact one-sided McNemar with `math.comb`, tolerance check).
- **metrics expected**: faithful rate ≈ step 5; gate pass (C7).
- **scene**: `prompt` label `Prompt v1`, idle; `gate` status **active**, badge `pass` (good); `baseline` same. Flows as step 6, except flow 2 `verdicts` judge→gate is kind **response** with label `{sut_v1_rerun.faithful_rate} faithful: pass`.

## Step 8 — `recap`

- **short** "Recap" · **chapter** recap · **variant** `sut_v1` (production stays on v1)
- **title** "Recap: measure the judge, then let it gate"
- **body**
  1. "Labeled data defines what *faithful* means. Calibration shows how well each judge matches that definition: {judge_naive.catch_rate}, {judge_faithfulness.catch_rate} and {judge_rubric.catch_rate} of unfaithful summaries caught, at {judge_naive.judge_calls_per_item}, {judge_faithfulness.judge_calls_per_item} and {judge_rubric.judge_calls_per_item} calls each. A paired gate with a tolerance blocked the engaging prompt ({gate.v1_v2.drop}-point drop) and passed an unchanged rerun."
  2. "Methodology: SummEval (MIT), {n} articles, {items} expert-labeled summaries for calibration (consistency 5.0 vs ≤ 3.0; ambiguous ones excluded), one pass per variant. The judge is a different model family from the generator. CI replays the recorded verdicts of this run."
- **scene**: step 7 layout, all idle, `gate` badge `blocks v2` (good), `agreement` badge `{judge_rubric.catch_rate} caught` (info). One flow: `article` dataset→summarizer order 0.

---

## Step / variant summary

| Step | Chapter | Variant | Expected movement (hypothesis) |
|---|---|---|---|
| vibe-check | problem | — | all `—` |
| naive-judge | technique | judge_naive | baseline calibration |
| off-the-shelf | tradeoff | judge_faithfulness | calls ×3, cost ↑, catch ↓ vs rubric |
| rubric-judge | technique | judge_rubric | catch ↑ |
| baseline | technique | sut_v1 | faithful high |
| gate-catches | technique | sut_v2 | faithful ↓, gen cost ↑, gate fail |
| noise-floor | tradeoff | sut_v1_rerun | ≈ baseline, gate pass |
| recap | recap | sut_v1 | — |

`provenance.models`: `generator` → `deepseek-v4.1-flash`, `judge` → `gpt-6-luna`. `provenance.datasets`: SummEval (MIT, pinned revision, subset string, sample size 83). `provenance.notes` (computed): pricing version ("costs at OpenCode Go list prices"), label rule, pair design, judge versions, GEval scoring mode (logprob-weighted or raw), DeepEval version, `judge_error_rate`, the CI-replay statement.
