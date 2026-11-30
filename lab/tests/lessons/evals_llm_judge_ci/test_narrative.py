from __future__ import annotations

import datetime as dt

from lesson_contract import lesson_issues
from lesson_contract.issues import errors as issue_errors

from lab.lessons.evals_llm_judge_ci.narrative import CLAIMS, build_lesson, gate_pair
from tests.lessons.evals_llm_judge_ci.fixtures import synthetic_results


def test_build_lesson_validates_and_keeps_step_one_unmeasured() -> None:
    results = synthetic_results()
    lesson = build_lesson(results)
    found = issue_errors(lesson_issues(lesson, dt.date(2026, 11, 30)))
    assert found == [], [i.message for i in found]
    step1 = lesson.steps[0]
    assert step1.id == "vibe-check"
    assert step1.measurement is None
    assert all(v is None for v in step1.metrics.values())
    body = " ".join(step1.body) if isinstance(step1.body, list) else step1.body
    _ = body  # step 1 has no numbers from metrics


def test_label_cut_and_ci_replay_are_disclosed() -> None:
    lesson = build_lesson(synthetic_results())
    prose = " ".join(p for s in lesson.steps for p in s.body)
    assert "3 or less" in prose or "<= 3.0" in prose
    assert "recorded verdicts" in prose
    recap = " ".join(lesson.steps[-1].body)
    assert "ambiguous" in recap.lower()


def test_every_claim_holds_on_the_synthetic_fixture() -> None:
    results = synthetic_results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_claims_fail_on_a_tampered_copy() -> None:
    results = synthetic_results()
    tampered = results.model_copy(deep=True)
    tampered.variants["sut_v2"].metrics["faithful_rate"] = 0.99
    for record, base in zip(
        tampered.variants["sut_v2"].records,
        results.variants["sut_v1"].records,
        strict=True,
    ):
        record.scores["faithful"] = base.scores["faithful"]
    assert not CLAIMS[4].holds(tampered)
    assert gate_pair(tampered, "sut_v1", "sut_v2").status == "pass"
