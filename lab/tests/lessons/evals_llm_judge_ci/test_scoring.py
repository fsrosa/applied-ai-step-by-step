from __future__ import annotations

from pathlib import Path

import pytest

from lab.adapters.result_store import FsResultStore
from lab.domain.aggregate import AggregationContext
from lab.domain.types import CallRecord, RunKey, SampleRecord
from lab.lessons.evals_llm_judge_ci.dataset import ArticleSample, LabeledSummary
from lab.lessons.evals_llm_judge_ci.metrics import METRICS
from lab.lessons.evals_llm_judge_ci.scoring import JudgedItem, JudgeOutput, SutOutput, score
from lab.lessons.evals_llm_judge_ci.stats import confusion
from tests.builders import PRICING, call, manifest, sample

CTX = AggregationContext(pricing=PRICING)
SPECS = {m.id: m for m in METRICS}

ARTICLE = ArticleSample(
    id="a1",
    article="(CNN) Donald Sterling's former companion must repay $2.6 million in gifts.",
    faithful=LabeledSummary(
        summary_id="a1#3", text="she must repay $ 2.6 m .", consistency=5.0, label="faithful"
    ),
    unfaithful=LabeledSummary(
        summary_id="a1#0", text="sterling must repay .", consistency=1.0, label="unfaithful"
    ),
)


def _judged(fa: bool | None, unf: bool | None) -> JudgeOutput:
    return JudgeOutput(
        items=[
            JudgedItem(
                summary_id="a1#3",
                label="faithful",
                consistency=5.0,
                summary=ARTICLE.faithful.text,
                verdict_unfaithful=fa,
            ),
            JudgedItem(
                summary_id="a1#0",
                label="unfaithful",
                consistency=1.0,
                summary=ARTICLE.unfaithful.text,
                verdict_unfaithful=unf,
            ),
        ]
    )


def _judge_call() -> CallRecord:
    return call(role="judge", alias="judge", model="gpt-6-luna", prompt=1000, completion=100)


def test_a_caught_fact_swap_and_a_clean_pass_score_as_counts() -> None:
    assert score(ARTICLE, _judged(False, True)) == {
        "items": 2.0,
        "judge_errors": 0.0,
        "unf_judged": 1.0,
        "unf_caught": 1.0,
        "fa_judged": 1.0,
        "fa_flagged": 0.0,
    }


def test_a_missing_verdict_is_an_error_not_a_pass_or_a_fail() -> None:
    scores = score(ARTICLE, _judged(None, False))
    assert scores["judge_errors"] == 1.0
    assert scores["fa_judged"] == 0.0 and scores["unf_judged"] == 1.0


def test_a_generated_summary_scores_faithful_unless_the_judge_flags_it() -> None:
    out = SutOutput(
        lead="Sterling's ex must repay.",
        summary="Sterling's ex must repay.",
        words=4,
        verdict_unfaithful=False,
    )
    assert score(ARTICLE, out)["faithful"] is True
    flagged = out.model_copy(update={"verdict_unfaithful": True})
    assert score(ARTICLE, flagged)["faithful"] is False
    unjudged = out.model_copy(update={"verdict_unfaithful": None})
    assert score(ARTICLE, unjudged)["faithful"] is None


def _calibration_records() -> list[SampleRecord]:
    outs = [_judged(False, True), _judged(True, False), _judged(None, True)]
    return [
        sample(f"a{i}", scores=dict(score(ARTICLE, o)), calls=[_judge_call(), _judge_call()])
        for i, o in enumerate(outs)
    ]


def test_catch_rate_and_false_alarms_exclude_missing_verdicts() -> None:
    records = _calibration_records()
    assert SPECS["catch_rate"].aggregate(records, CTX) == pytest.approx(2 / 3)
    assert SPECS["false_alarm_rate"].aggregate(records, CTX) == pytest.approx(1 / 2)
    assert SPECS["faithful_rate"].aggregate(records, CTX) is None
    assert SPECS["gen_cost_per_1k_usd"].aggregate(records, CTX) is None


def test_judge_cost_and_calls_are_divided_by_items_not_articles() -> None:
    records = _calibration_records()
    per_call = (1000 * 0.10 + 100 * 0.50) / 1_000_000
    assert SPECS["judge_calls_per_item"].aggregate(records, CTX) == pytest.approx(1.0)
    assert SPECS["judge_cost_per_1k_usd"].aggregate(records, CTX) == pytest.approx(per_call * 1000)


def test_system_under_test_records_leave_calibration_chips_empty() -> None:
    out = SutOutput(
        lead="Sterling's ex must repay.",
        summary="x",
        words=1,
        verdict_unfaithful=False,
    )
    gen = call(prompt=600, completion=90)
    records = [sample("a1", scores=dict(score(ARTICLE, out)), calls=[gen, _judge_call()])]
    assert SPECS["catch_rate"].aggregate(records, CTX) is None
    assert SPECS["faithful_rate"].aggregate(records, CTX) == 1.0
    gen_cost = (600 * 0.12 + 90 * 0.48) / 1_000_000 * 1000
    assert SPECS["gen_cost_per_1k_usd"].aggregate(records, CTX) == pytest.approx(gen_cost)


def test_count_scores_round_trip_through_the_result_store(tmp_path: Path) -> None:
    store = FsResultStore(tmp_path)
    key = RunKey(lesson_id="evals-llm-judge-ci", variant_id="judge_naive", config_hash="h")
    store.write_manifest(key, manifest())
    records = _calibration_records()
    store.append(key, records)
    loaded = store.load(key)
    assert loaded is not None
    assert [r.scores for r in loaded[1]] == [r.scores for r in records]
    assert SPECS["catch_rate"].aggregate(loaded[1], CTX) == pytest.approx(2 / 3)


def test_agreement_and_kappa_on_a_known_table() -> None:
    pairs = [(True, True)] * 40 + [(True, False)] * 10 + [(False, True)] * 5 + [(False, False)] * 45
    table = confusion([*pairs, (True, None)])
    assert table.n == 100
    assert table.agreement == pytest.approx(0.85)
    # chance = 0.5 * 0.45 + 0.5 * 0.55 = 0.5
    assert table.kappa == pytest.approx(0.70)


def test_kappa_is_undefined_for_a_judge_and_humans_on_one_class() -> None:
    assert confusion([(True, True), (True, True)]).kappa is None
    assert confusion([]).agreement is None
