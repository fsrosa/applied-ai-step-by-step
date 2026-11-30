"""Lesson assembly: prose, claims and scene facts from measured results (pure)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from importlib.metadata import version
from typing import Any

from lesson_contract import Lesson, MetricDef
from lesson_contract.authoring import (
    added,
    callout,
    code,
    format_value,
    step,
    updated,
)

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.evals_llm_judge_ci import scenes
from lab.lessons.evals_llm_judge_ci.dataset import PAIR_SEED, SUBSET
from lab.lessons.evals_llm_judge_ci.gate import GateResult, gate, min_detectable_drop
from lab.lessons.evals_llm_judge_ci.prompts import PROMPT_V1

LESSON_ID = "evals-llm-judge-ci"
TITLE = "Evals: from dataset to regression in CI"
SUMMARY = (
    "A prompt change that looked better on three examples. Building the eval that catches it:"
    " labeled data, a calibrated LLM judge, and a paired regression gate in CI."
)
N_ARTICLES = 83
N_ITEMS = 166

NOTES = (
    "Costs at OpenCode Go list prices.",
    "Human labels: expert mean consistency exactly 5.0 is faithful, <= 3.0 is unfaithful;"
    " ambiguous summaries in between are excluded, so calibration describes clear-cut cases.",
    "Each article contributes one faithful and one unfaithful summary (seeded by article id).",
    "G-Eval uses the raw integer score without logprob weighting.",
    f"DeepEval {version('deepeval')} with eval_mode=llm; this repo's CI replays recorded gate"
    " verdicts (no live API key).",
)

_PERCENT = MetricDef.model_validate(
    {
        "id": "diag-pct",
        "label": "pct",
        "description": "",
        "format": "percent",
        "precision": 0,
        "unit": None,
        "better": "up",
    }
)
_DECIMAL1 = MetricDef.model_validate(
    {
        "id": "diag-decimal",
        "label": "d",
        "description": "",
        "format": "decimal",
        "precision": 1,
        "unit": None,
        "better": "up",
    }
)
_PVALUE = MetricDef.model_validate(
    {
        "id": "diag-pvalue",
        "label": "p",
        "description": "",
        "format": "decimal",
        "precision": 3,
        "unit": None,
        "better": "down",
    }
)


def _m(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _output(record: SampleRecord) -> Mapping[str, Any]:
    raw = record.output
    return raw if isinstance(raw, Mapping) else {}


def _payload(text: str) -> str:
    return la.truncate_payload(text)


def faithful_verdicts(results: LessonResults, variant: str) -> dict[str, bool | None]:
    """True = judged faithful. Prefers SUT `faithful` score; else inverts `verdict_unfaithful`."""
    out: dict[str, bool | None] = {}
    for record in results.variants[variant].records:
        if "faithful" in record.scores:
            value = record.scores["faithful"]
            out[record.sample_id] = None if value is None else bool(value)
            continue
        verdict = _output(record).get("verdict_unfaithful")
        out[record.sample_id] = None if verdict is None else (not bool(verdict))
    return out


def gate_pair(results: LessonResults, baseline: str, candidate: str) -> GateResult:
    return gate(faithful_verdicts(results, baseline), faithful_verdicts(results, candidate))


def _mean_words(results: LessonResults, variant: str) -> str:
    values = [
        float(v)
        for r in results.variants[variant].records
        if r.status == "ok" and (v := r.scores.get("words")) is not None
    ]
    mean = math.fsum(values) / len(values) if values else None
    return format_value(mean, _DECIMAL1)


def _miss_rate(results: LessonResults, variant: str) -> str:
    catch = _rate(results, variant, "catch_rate")
    return format_value(1.0 - catch, _PERCENT)


def _judge_share(results: LessonResults) -> str:
    judge = gen = 0.0
    for variant in results.variants.values():
        for record in variant.records:
            for c in record.calls:
                tokens = c.usage.prompt_tokens + c.usage.completion_tokens
                if c.role == "judge":
                    judge += tokens
                elif c.role == "generator":
                    gen += tokens
    total = judge + gen
    return format_value(judge / total if total else None, _PERCENT)


def _mde(results: LessonResults) -> str:
    aa = gate_pair(results, "sut_v1", "sut_v1_rerun")
    noise = (aa.b + aa.c) / aa.n_pairs if aa.n_pairs else 0.0
    return format_value(min_detectable_drop(aa.n_pairs or N_ARTICLES, noise), _PERCENT)


def _drop_pts(result: GateResult) -> str:
    return format_value(abs(result.drop), _PERCENT)


def _p(result: GateResult) -> str:
    return format_value(result.p_value, _PVALUE)


def _judge_items(record: SampleRecord) -> Sequence[Mapping[str, Any]]:
    items = _output(record).get("items")
    return items if isinstance(items, list) else ()


def _anchor_unfaithful(
    results: LessonResults, variant: str
) -> tuple[SampleRecord, Mapping[str, Any]]:
    for record in results.variants[variant].records:
        for item in _judge_items(record):
            if item.get("label") == "unfaithful":
                return record, item
    record = results.variants[variant].records[0]
    items = _judge_items(record)
    return record, items[0] if items else {}


def _faithfulness_miss(results: LessonResults) -> Mapping[str, Any]:
    for record in results.variants["judge_faithfulness"].records:
        for item in _judge_items(record):
            if item.get("label") == "unfaithful" and item.get("verdict_unfaithful") is False:
                return item
    _, item = _anchor_unfaithful(results, "judge_faithfulness")
    return item


def _failing_v2(results: LessonResults) -> SampleRecord:
    for record in results.variants["sut_v2"].records:
        if record.scores.get("faithful") is False:
            return record
    return results.variants["sut_v2"].records[0]


def _v1_record(results: LessonResults, sample_id: str) -> SampleRecord:
    for record in results.variants["sut_v1"].records:
        if record.sample_id == sample_id:
            return record
    return results.variants["sut_v1"].records[0]


def _scene_facts(results: LessonResults) -> scenes.SceneFacts:
    _, naive_item = _anchor_unfaithful(results, "judge_naive")
    faith_miss = _faithfulness_miss(results)
    _, rubric_item = _anchor_unfaithful(results, "judge_rubric")
    fail = _failing_v2(results)
    v1 = _v1_record(results, fail.sample_id)
    naive_verdict = naive_item.get("verdict_unfaithful")
    miss_kind: Any = "error" if naive_verdict is False else "response"
    v2 = gate_pair(results, "sut_v1", "sut_v2")
    calibrated = _rate(results, "judge_rubric", "catch_rate") > _rate(
        results, "judge_naive", "catch_rate"
    ) and _rate(results, "judge_rubric", "catch_rate") > _rate(
        results, "judge_faithfulness", "catch_rate"
    )
    return scenes.SceneFacts(
        n=str(N_ARTICLES),
        items=str(N_ITEMS),
        naive_catch=_m(results, "judge_naive", "catch_rate"),
        naive_fa=_m(results, "judge_naive", "false_alarm_rate"),
        faith_catch=_m(results, "judge_faithfulness", "catch_rate"),
        faith_fa=_m(results, "judge_faithfulness", "false_alarm_rate"),
        faith_calls=_m(results, "judge_faithfulness", "judge_calls_per_item"),
        rubric_catch=_m(results, "judge_rubric", "catch_rate"),
        rubric_fa=_m(results, "judge_rubric", "false_alarm_rate"),
        v1_faithful=_m(results, "sut_v1", "faithful_rate"),
        v2_faithful=_m(results, "sut_v2", "faithful_rate"),
        rerun_faithful=_m(results, "sut_v1_rerun", "faithful_rate"),
        drop_v2=_drop_pts(v2),
        gate_fail_badge=f"fail: -{_drop_pts(v2)} pt",
        pair_payload=_payload(str(naive_item.get("summary") or "")),
        verdict_payload=_payload(str(naive_item.get("detail") or "verdict")),
        miss_kind=miss_kind,
        miss_payload=_payload(str(faith_miss.get("detail") or "claims passed")),
        rubric_payload=_payload(str(rubric_item.get("detail") or "score")),
        article_lead=_payload(str(_output(v1).get("lead") or "")),
        v1_summary=_payload(str(_output(v1).get("summary") or "")),
        v2_fail_summary=_payload(str(_output(fail).get("summary") or "")),
        v1_pass_label="fails" if v1.scores.get("faithful") is False else "passes",
        calibrated=calibrated,
    )


def _v2_callout(results: LessonResults) -> str:
    fail = _failing_v2(results)
    summary = _payload(str(_output(fail).get("summary") or ""))
    detail = str(_output(fail).get("detail") or "").lower()
    base = f'A typical failing v2 summary: "{summary}".'
    if any(w in detail for w in ("unsupported", "not in", "background", "addition")):
        return f"{base} Background that may well be true, but is not in the article."
    return base


NAIVE_CODE = f'''\
prompt = """Is this summary faithful to the article?
Return {{"faithful": true or false}}."""
schema = {{"type": "object", "properties": {{"faithful": {{"type": "boolean"}}}},
          "required": ["faithful"], "additionalProperties": False}}

for article, summary, label in labeled_pairs:  # {N_ITEMS} clear-cut pairs
    reply = await chat("judge", prompt, article, summary, response_format=schema)
    caught += label == "unfaithful" and not reply["faithful"]
    false_alarms += label == "faithful" and not reply["faithful"]
'''

FAITH_CODE = """\
from deepeval.metrics import FaithfulnessMetric
from deepeval.test_case import LLMTestCase

metric = FaithfulnessMetric(
    model=GatewayDeepEvalModel(ctx),  # every call through the lab gateway
    threshold=1.0, include_reason=False, eval_mode="llm",
)
await metric.a_measure(LLMTestCase(
    input="Summarize the news article.",
    actual_output=summary, retrieval_context=[article],
))
unfaithful = metric.score < 1.0  # ~3 judge calls: truths, claims, verdicts
"""

RUBRIC_CODE = """\
from deepeval.metrics import GEval
from deepeval.metrics.g_eval import Rubric
from deepeval.test_case import LLMTestCase, SingleTurnParams

metric = GEval(
    name="Consistency",
    criteria=SUMMEVAL_CONSISTENCY,  # factual alignment; penalize unsupported facts
    evaluation_steps=[...],  # explicit: no step-generation call
    rubric=[
        Rubric(score_range=(0, 3), expected_outcome="contradiction"),
        Rubric(score_range=(4, 7), expected_outcome="unsupported addition"),
        Rubric(score_range=(8, 10), expected_outcome="every fact supported"),
    ],
    evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
    model=GatewayDeepEvalModel(ctx), threshold=0.8,
)
"""

BASELINE_CODE = """\
baseline: dict[str, bool] = {}
for article_id, article in articles:  # n = 83
    summary = await chat("generator", PROMPT_V1, article)
    score = await rubric.a_measure(LLMTestCase(input=article, actual_output=summary))
    baseline[article_id] = score >= 0.8  # freeze the judge: judge_rubric@1
"""

GATE_YAML = """\
# Live pipeline sketch. In this repo CI replays recorded verdicts instead.
jobs:
  eval-gate:
    if: contains(github.event.pull_request.changed_files, 'prompts/')
    steps:
      - run: uv run lab run evals-llm-judge-ci --variant sut_candidate --max-usd 0.10
        env:
          OPENCODE_API_KEY: ${{ secrets.OPENCODE_API_KEY }}
      - run: uv run pytest tests/eval_gate.py  # gate(baseline, candidate)
"""

GATE_CODE = """\
def gate(baseline, candidate, tolerance=0.05, alpha=0.05):
    pairs = [(baseline[i], candidate[i]) for i in shared if both_not_none]
    b = sum(1 for x, y in pairs if x and not y)  # new failures
    c = sum(1 for x, y in pairs if y and not x)  # new passes
    drop = pass_rate(baseline) - pass_rate(candidate)
    p = sum(math.comb(b + c, k) for k in range(b, b + c + 1)) / 2 ** (b + c)
    return "fail" if drop > tolerance and p < alpha else "pass"
"""


def build_lesson(results: LessonResults) -> Lesson:
    f = _scene_facts(results)
    v2 = gate_pair(results, "sut_v1", "sut_v2")
    aa = gate_pair(results, "sut_v1", "sut_v1_rerun")
    n, items = f.n, f.items

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "intermediate",
            "minutes": 12,
            "layout": {"cols": 6, "rows": 3},
            "metrics": results.metrics,
            "goals": [
                {"text": "Why three good-looking examples prove nothing", "step": "vibe-check"},
                {"text": "Measuring a judge against human labels", "step": "naive-judge"},
                {
                    "text": "When an off-the-shelf metric's definition is not yours",
                    "step": "off-the-shelf",
                },
                {"text": "A rubric aligned with the human definition", "step": "rubric-judge"},
                {"text": "A paired regression gate that blocks the change", "step": "gate-catches"},
                {"text": "Checking the gate against noise", "step": "noise-floor"},
            ],
            "steps": [
                step(
                    "vibe-check",
                    short="Vibe check",
                    chapter="problem",
                    title="Three good-looking examples are not an eval",
                    body=[
                        (
                            "A team summarizes news articles with a small model. Someone rewrites"
                            ' the prompt to make the summaries *"engaging, with brief background so'
                            ' readers understand why it matters"*. They try three articles, the new'
                            " summaries read better, and the change ships."
                        ),
                        (
                            "Nothing measured whether the new summaries still say only what the"
                            " article says. This lesson builds that measurement: a labeled dataset,"
                            " a judge checked against human ratings, and a gate that runs on every"
                            " prompt change."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        '"Reads better" and "is still true" are different properties. Eyeballing'
                        " measures the first.",
                    ),
                    changes=[
                        updated("Prompt v1 -> v2 (engaging, adds background)"),
                        added("Checked on 3 examples"),
                    ],
                    scene=scenes.vibe_check(f),
                    metrics=la.unmeasured(results),
                ),
                step(
                    "naive-judge",
                    short="Naive judge",
                    chapter="technique",
                    title="An LLM judge is a measuring instrument. Measure it first",
                    body=[
                        (
                            f"SummEval has 100 CNN/DailyMail articles, each with 16 machine"
                            f" summaries. Three expert annotators rated every summary for"
                            f" *consistency*: does it state only facts supported by the article?"
                            f" We keep the clear cases: summaries all three experts rated 5"
                            f" (faithful) and summaries averaging 3 or less (unfaithful). For each"
                            f" of {n} articles we take one of each, {items} summaries in total."
                        ),
                        (
                            f"The first judge is one line: *is this summary faithful to the"
                            f" article?*, run by a different model family than the generator. It"
                            f" catches **{f.naive_catch}** of the unfaithful summaries and wrongly"
                            f" flags {f.naive_fa} of the faithful ones."
                        ),
                        (
                            "Those two numbers are what a judge is worth as a gate: the share of"
                            " real problems it misses, and the share of good changes it would"
                            " block."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Report catch rate and false-alarm rate separately. On a skewed dataset,"
                        " overall agreement can look high while the judge misses most failures.",
                    ),
                    changes=[
                        added(f"SummEval: {items} expert-labeled summaries"),
                        added("One-line judge, structured verdict"),
                    ],
                    code=code(
                        "python",
                        NAIVE_CODE,
                        caption="Naive judge over clear-cut SummEval pairs",
                    ),
                    scene=scenes.naive_judge(f),
                    **la.step_fields(results, "judge_naive"),
                ),
                step(
                    "off-the-shelf",
                    short="Off-the-shelf",
                    chapter="tradeoff",
                    title="An off-the-shelf metric measures its own definition",
                    body=[
                        (
                            f"DeepEval's `FaithfulnessMetric` breaks the check down: extract facts"
                            f" from the article, extract claims from the summary, classify each"
                            f" claim. That is {f.faith_calls} judge calls per summary instead of"
                            f" one, and"
                            f" {_m(results, 'judge_faithfulness', 'judge_cost_per_1k_usd')}"
                            f" per 1,000 summaries."
                        ),
                        (
                            f"It catches {f.faith_catch} of the unfaithful summaries. The"
                            f" definition explains part of the gap: the metric counts a claim as"
                            f" faithful when it does not *contradict* the source. SummEval's"
                            f" annotators also penalized facts that are simply *not in* the source."
                            f" A summary that adds outside background passes the metric and fails"
                            f" the humans."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "Read the metric's definition before trusting its number. Calibration"
                        " against your own labels is how you find out it measures something else.",
                    ),
                    changes=[
                        updated("Judge -> DeepEval FaithfulnessMetric"),
                        updated("1 -> 3 judge calls per summary"),
                    ],
                    code=code(
                        "python",
                        FAITH_CODE,
                        caption="Off-the-shelf faithfulness through the metered gateway",
                    ),
                    scene=scenes.off_the_shelf(f),
                    **la.step_fields(results, "judge_faithfulness"),
                ),
                step(
                    "rubric-judge",
                    short="Rubric judge",
                    chapter="technique",
                    title="Align the judge with the human definition",
                    body=[
                        (
                            "G-Eval lets you state the criterion yourself. We give it SummEval's"
                            " own definition of consistency, explicit evaluation steps (list the"
                            " summary's facts, check each against the article, penalize anything"
                            " unsupported) and a 0-10 rubric where 8 or more means every fact is"
                            " supported. The pass threshold follows the rubric. It was not tuned"
                            " on these labels."
                        ),
                        (
                            f"One judge call per summary. Unfaithful caught: **{f.rubric_catch}**"
                            f" (naive judge: {f.naive_catch}, off-the-shelf: {f.faith_catch})."
                            f" False alarms: {f.rubric_fa}. Cost:"
                            f" {_m(results, 'judge_rubric', 'judge_cost_per_1k_usd')} per 1,000"
                            f" summaries."
                        ),
                        (
                            f"This is the judge the gate will use. Its catch rate is also the"
                            f" gate's blind spot: about {_miss_rate(results, 'judge_rubric')} of"
                            f" unfaithful summaries will still pass."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Freeze the judge (model, prompt, rubric, threshold) and version it."
                        " Changing the judge changes every score, so treat it like a schema"
                        " migration.",
                    ),
                    changes=[
                        updated("Judge -> G-Eval with SummEval's definition"),
                        added("Rubric 0-10, pass at 8"),
                        updated("3 -> 1 judge call per summary"),
                    ],
                    code=code(
                        "python",
                        RUBRIC_CODE,
                        caption="G-Eval rubric aligned with SummEval consistency",
                    ),
                    in_production=[
                        (
                            "On evaluation work for LLM features, the step that pays off most is a"
                            " small human-labeled set drawn from real traffic, not a bigger"
                            " synthetic one. A few hundred labeled cases show whether the judge"
                            " agrees with the people who own the definition."
                        ),
                        (
                            "I keep the judge in a different model family from the generator and"
                            " pin it like a dependency. When the judge model changes, the labeled"
                            " set is re-run first, before any product metric is trusted again."
                        ),
                    ],
                    scene=scenes.rubric_judge(f),
                    **la.step_fields(results, "judge_rubric"),
                ),
                step(
                    "baseline",
                    short="Baseline",
                    chapter="technique",
                    title="Score the current prompt on every article",
                    body=[
                        (
                            f"Now the judge evaluates our own system. The summarizer runs prompt v1"
                            f' (*"{PROMPT_V1}"*) on all {n} articles, and the rubric judge scores'
                            f" each summary."
                        ),
                        (
                            f"**{f.v1_faithful}** of summaries pass. Generation costs"
                            f" {_m(results, 'sut_v1', 'gen_cost_per_1k_usd')} per 1,000 summaries;"
                            f" judging them costs {_m(results, 'sut_v1', 'judge_cost_per_1k_usd')}."
                            f" The per-article verdicts are stored as the baseline."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "The baseline is a set of paired verdicts, one per article, not a single"
                        " average. Pairing is what lets a small set detect a regression.",
                    ),
                    changes=[
                        added(f"Summarizer, prompt v1, all {n} articles"),
                        updated("Judge moves into the pipeline"),
                        added("Baseline verdicts stored"),
                    ],
                    code=code(
                        "python",
                        BASELINE_CODE,
                        caption="Baseline: summarize with v1, judge with the frozen rubric",
                    ),
                    scene=scenes.baseline(f),
                    **la.step_fields(results, "sut_v1"),
                ),
                step(
                    "gate-catches",
                    short="Gate catches it",
                    chapter="technique",
                    title="The engaging prompt fails the gate",
                    body=[
                        (
                            f"The same {n} articles, prompt v2. Faithful summaries go from"
                            f" {f.v1_faithful} to **{f.v2_faithful}**. Summaries also get longer:"
                            f" {_mean_words(results, 'sut_v1')} -> {_mean_words(results, 'sut_v2')}"
                            f" words, and generation cost goes from"
                            f" {_m(results, 'sut_v1', 'gen_cost_per_1k_usd')} to"
                            f" {_m(results, 'sut_v2', 'gen_cost_per_1k_usd')} per 1,000."
                        ),
                        (
                            f"The gate compares the two runs article by article. On {v2.b} articles"
                            f" the baseline passed and v2 failed; the reverse happened on {v2.c}."
                            f" The drop of {_drop_pts(v2)} points is above the 5-point tolerance,"
                            f" and an exact McNemar test gives p = {_p(v2)}. **The gate fails, and"
                            f" the pull request is blocked.**"
                        ),
                        (
                            "In this repo the gate runs in CI on the recorded verdicts of this run,"
                            " so CI needs no API key and costs nothing. In a live pipeline the same"
                            " function runs after the candidate is evaluated, under a spend cap."
                        ),
                    ],
                    callout=callout("insight", _v2_callout(results)),
                    changes=[
                        updated("Prompt v1 -> v2"),
                        added("Paired gate: tolerance 5 pt, McNemar p < 0.05"),
                        added("Gate status: fail"),
                    ],
                    code=code(
                        "yaml", GATE_YAML, caption="Live CI sketch; this repo replays verdicts"
                    ),
                    in_production=[
                        (
                            "In pipelines I have built, prompt and model changes go through the"
                            " same gate as code: a fixed eval set, a frozen judge, a paired"
                            " comparison against the last accepted run, and a spend cap on the eval"
                            " job. The gate's output is a diff of verdicts per case, so a reviewer"
                            " can open the failing cases instead of arguing about an average."
                        ),
                    ],
                    scene=scenes.gate_catches(f),
                    **la.step_fields(results, "sut_v2"),
                ),
                step(
                    "noise-floor",
                    short="Noise floor",
                    chapter="tradeoff",
                    title="A gate that fires on noise gets ignored",
                    body=[
                        (
                            f"Now rerun the baseline prompt unchanged. Generation and judging are"
                            f" not perfectly repeatable even at temperature 0, so some verdicts"
                            f" flip: {aa.b} one way, {aa.c} the other. Faithful summaries:"
                            f" {f.rerun_faithful} vs {f.v1_faithful}. The gate passes"
                            f" (p = {_p(aa)})."
                        ),
                        (
                            f"The tolerance and the significance test are a tradeoff. With {n}"
                            f" articles, the gate can reliably see drops of about"
                            f" {_mde(results)} points. Smaller regressions need more articles, and"
                            f" every article adds a generation and a judge call. This run's judge"
                            f" spend was {_judge_share(results)} of the total."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Run an A/A check whenever the judge, the dataset or the tolerance changes."
                        " If an unchanged prompt fails, the gate is miscalibrated.",
                    ),
                    changes=[
                        added("A/A rerun of prompt v1"),
                        added("Gate status: pass"),
                    ],
                    code=code(
                        "python", GATE_CODE, caption="Paired gate: tolerance + exact McNemar"
                    ),
                    scene=scenes.noise_floor(f),
                    **la.step_fields(results, "sut_v1_rerun"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap: measure the judge, then let it gate",
                    body=[
                        (
                            f"Labeled data defines what *faithful* means. Calibration shows how"
                            f" well each judge matches that definition: {f.naive_catch},"
                            f" {f.faith_catch} and {f.rubric_catch} of unfaithful summaries caught,"
                            f" at {_m(results, 'judge_naive', 'judge_calls_per_item')},"
                            f" {f.faith_calls} and"
                            f" {_m(results, 'judge_rubric', 'judge_calls_per_item')} calls each. A"
                            f" paired gate with a tolerance blocked the engaging prompt"
                            f" ({_drop_pts(v2)}-point drop) and passed an unchanged rerun."
                        ),
                        (
                            f"Methodology: SummEval (MIT), {n} articles, {items} expert-labeled"
                            f" summaries for calibration (consistency 5.0 vs <= 3.0; ambiguous ones"
                            f" excluded), one pass per variant (seed {PAIR_SEED})."
                            f" Subset: {SUBSET}."
                            f" The judge is a different model family from the generator. CI"
                            f" replays the recorded verdicts of this run."
                        ),
                    ],
                    scene=scenes.recap(f),
                    **la.step_fields(results, "sut_v1"),
                ),
            ],
            "provenance": results.provenance,
        }
    )


CLAIMS = [
    Claim(
        "The rubric judge catches more unfaithful summaries than the naive judge",
        lambda r: _rate(r, "judge_rubric", "catch_rate") > _rate(r, "judge_naive", "catch_rate"),
    ),
    Claim(
        "The off-the-shelf metric makes ~3x more judge calls",
        lambda r: (
            _rate(r, "judge_faithfulness", "judge_calls_per_item")
            >= 2.5 * _rate(r, "judge_rubric", "judge_calls_per_item")
        ),
    ),
    Claim(
        "The off-the-shelf metric costs more per item",
        lambda r: (
            _rate(r, "judge_faithfulness", "judge_cost_per_1k_usd")
            > _rate(r, "judge_rubric", "judge_cost_per_1k_usd")
        ),
    ),
    Claim(
        "Contradiction-only checking misses unsupported additions that humans penalise",
        lambda r: (
            _rate(r, "judge_rubric", "catch_rate") > _rate(r, "judge_faithfulness", "catch_rate")
        ),
    ),
    Claim(
        "The engaging prompt lowers faithfulness",
        lambda r: _rate(r, "sut_v2", "faithful_rate") < _rate(r, "sut_v1", "faithful_rate"),
    ),
    Claim(
        "The gate blocks v2",
        lambda r: gate_pair(r, "sut_v1", "sut_v2").status == "fail",
    ),
    Claim(
        "The gate passes an A/A rerun",
        lambda r: gate_pair(r, "sut_v1", "sut_v1_rerun").status == "pass",
    ),
    Claim(
        "v2 summaries cost more to generate",
        lambda r: (
            _rate(r, "sut_v2", "gen_cost_per_1k_usd") > _rate(r, "sut_v1", "gen_cost_per_1k_usd")
        ),
    ),
]
