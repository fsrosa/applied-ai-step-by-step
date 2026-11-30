"""Scenarios 4, 8, 9, 10 and 11 end to end with the fake gateway and a tmp repository tree."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest
from lesson_contract import Lesson, canonical_json

from lab.domain import issues as codes
from lab.orchestration.export import ExportOptions, export_lesson
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, fake_responder


def _codes(report: object) -> list[str]:
    return [i.code for i in report.issues if i.blocking]  # type: ignore[attr-defined]


async def test_fake_run_then_export_writes_a_canonical_placeholder_lesson(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    summary = await run_lesson(LESSON, RunOptions(), h.deps)
    assert summary.status == "complete" and summary.exit_code == 0
    assert [v.measured for v in summary.variants] == [20, 20]

    report = export_lesson(LESSON, h.deps, h.io)
    assert report.ok, [i.render() for i in report.issues]
    text = (tmp_path / "lessons" / "toy-lesson.json").read_text()
    lesson = Lesson.model_validate_json(text)
    assert text == canonical_json(lesson)
    assert lesson.provenance.placeholder is True
    assert lesson.provenance.models[0].name == "deepseek-v4.1-flash"
    assert lesson.provenance.datasets[0].revision == "toy-1"
    assert lesson.steps[0].measurement is not None
    assert lesson.steps[0].measurement.sample_size == 20
    assert lesson.steps[1].metrics["parse_failure_rate"] == 0.0
    assert (lesson.steps[0].metrics["parse_failure_rate"] or 0) > 0
    assert lesson.steps[0].trace_url is None


async def test_exporting_twice_from_the_same_cache_is_byte_identical(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)
    export_lesson(LESSON, h.deps, h.io)
    first = (tmp_path / "lessons" / "toy-lesson.json").read_bytes()
    export_lesson(LESSON, h.deps, h.io)
    assert (tmp_path / "lessons" / "toy-lesson.json").read_bytes() == first


async def test_check_only_reports_without_writing(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io, ExportOptions(check_only=True))
    assert report.ok and report.written is None
    assert not (tmp_path / "lessons" / "toy-lesson.json").exists()


async def test_running_again_makes_zero_llm_calls(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)
    calls = len(h.gateway.requests)
    again = await run_lesson(LESSON, RunOptions(), h.deps)
    assert again.status == "up_to_date"
    assert len(h.gateway.requests) == calls


async def test_growing_the_sample_measures_only_the_new_samples(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(sample=10), h.deps)
    first = {
        v.variant_id: v for v in (await run_lesson(LESSON, RunOptions(sample=10), h.deps)).variants
    }
    assert all(v.measured == 0 for v in first.values())
    grown = await run_lesson(LESSON, RunOptions(sample=20), h.deps)
    assert [v.measured for v in grown.variants] == [10, 10]
    assert [v.cached_before for v in grown.variants] == [10, 10]


async def test_bumping_a_variant_version_remeasures_only_that_variant(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)
    bumped = dataclasses.replace(
        LESSON,
        variants=[LESSON.variants[0], dataclasses.replace(LESSON.variants[1], version="2")],  # type: ignore[type-var]
    )
    summary = await run_lesson(bumped, RunOptions(), h.deps)
    assert {v.variant_id: v.measured for v in summary.variants} == {
        "prompt_only": 0,
        "json_mode": 20,
    }


async def test_variants_are_interleaved_in_the_same_load_window(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(sample=4, concurrency=1), h.deps)
    measured = [r for r in h.gateway.requests if r.role == "generator"]
    kinds = ["json" if r.response_format else "prompt" for r in measured]
    assert kinds[:2] != ["prompt", "prompt"] or kinds[2:4] != ["prompt", "prompt"]
    assert sorted(kinds) == ["json"] * 4 + ["prompt"] * 4


async def test_a_step_without_a_cached_run_is_refused_with_run_it_first(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(variants=["prompt_only"]), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert _codes(report) == [codes.RUN_MISSING]
    assert "run it first" in report.issues[0].message
    assert not (tmp_path / "lessons" / "toy-lesson.json").exists()


async def test_a_hand_typed_number_is_refused_and_nothing_is_written(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)

    def tampered(results: object) -> Lesson:
        lesson = LESSON.build_lesson(results)  # type: ignore[arg-type]
        data = json.loads(canonical_json(lesson))
        data["steps"][1]["metrics"]["success_rate"] = 0.12
        return Lesson.model_validate(data)

    report = export_lesson(dataclasses.replace(LESSON, build_lesson=tampered), h.deps, h.io)
    [issue] = [i for i in report.issues if i.blocking]
    assert issue.code == codes.NUMBER_NOT_MEASURED
    assert "json-mode" in issue.message and "0.12" in issue.message
    assert not (tmp_path / "lessons" / "toy-lesson.json").exists()


async def test_a_crashed_sample_blocks_export(tmp_path: Path) -> None:
    def crashing(req: object) -> object:
        content = req.messages[-1].content  # type: ignore[attr-defined]
        if content == "What is 2 * 3?":
            return "null"
        return fake_responder(req)  # type: ignore[arg-type]

    def strict_score(q: object, out: object) -> dict[str, bool]:
        if out.value is None and out.raw == "null":  # type: ignore[attr-defined]
            raise KeyError("answer")
        return dict(LESSON.score(q, out))  # type: ignore[arg-type]

    lesson = dataclasses.replace(LESSON, score=strict_score)
    h = harness.make(tmp_path, responder=crashing)  # type: ignore[arg-type]
    summary = await run_lesson(lesson, RunOptions(sample=40), h.deps)
    assert sum(v.crashes for v in summary.variants) >= 1
    report = export_lesson(lesson, h.deps, h.io)
    assert codes.RUN_UNHEALTHY in _codes(report)


async def test_claims_are_enforced_on_live_runs(tmp_path: Path) -> None:
    def json_mode_is_worse(req: object) -> object:
        if req.response_format is not None:  # type: ignore[attr-defined]
            return "not json"
        return json.dumps({"answer": 1})

    h = harness.make(tmp_path, mode="live", responder=json_mode_is_worse)  # type: ignore[arg-type]
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    [issue] = [i for i in report.issues if i.blocking]
    assert issue.code == codes.CLAIM_FAILED
    assert "JSON mode lowers parse failures" in issue.message


async def test_claims_on_fake_numbers_are_reported_but_not_enforced(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=lambda req: "not json")
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert report.ok
    assert [i.code for i in report.issues if not i.blocking] == [codes.CLAIM_FAILED]


async def test_a_clean_live_run_exports_real_numbers(tmp_path: Path) -> None:
    h = harness.make(tmp_path, mode="live", responder=fake_responder)
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert report.ok, [i.render() for i in report.issues]
    lesson = Lesson.model_validate_json((tmp_path / "lessons" / "toy-lesson.json").read_text())
    assert lesson.provenance.placeholder is False
    assert lesson.provenance.lab_commit == "a" * 40
    assert lesson.provenance.notes is not None and "n = 20" in lesson.provenance.notes


async def test_a_dirty_tree_cannot_produce_real_numbers(tmp_path: Path) -> None:
    h = harness.make(tmp_path, mode="live", responder=fake_responder)
    h.git.dirty = True
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert report.ok
    assert codes.DIRTY_RUN in [i.code for i in report.issues]
    assert report.lesson is not None and report.lesson.provenance.placeholder is True


async def test_runs_from_different_commits_need_an_explicit_override(tmp_path: Path) -> None:
    h = harness.make(tmp_path, mode="live", responder=fake_responder)
    await run_lesson(LESSON, RunOptions(variants=["prompt_only"]), h.deps)
    h.git.commit = "b" * 40
    await run_lesson(LESSON, RunOptions(variants=["json_mode"]), h.deps)
    assert _codes(export_lesson(LESSON, h.deps, h.io)) == [codes.MIXED_COMMITS]
    report = export_lesson(LESSON, h.deps, h.io, ExportOptions(allow_mixed_commits=True))
    assert report.ok and report.lesson is not None
    assert "--allow-mixed-commits" in (report.lesson.provenance.notes or "")


async def test_a_fallback_served_call_blocks_export_unless_the_variant_declares_it(
    tmp_path: Path,
) -> None:
    from lab.adapters.fake_gateway import FakeReply

    def fallback(req: object) -> FakeReply:
        reply = fake_responder(req)  # type: ignore[arg-type]
        assert isinstance(reply, str)
        return FakeReply(content=reply, upstream_model="muse-wonder-1.0")

    h = harness.make(tmp_path, responder=fallback)
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert codes.MODEL_MISMATCH in _codes(report)
    assert codes.PRICING_MISSING in _codes(report)


async def test_a_live_run_refuses_to_overwrite_with_fake_data(tmp_path: Path) -> None:
    from lab.orchestration.runner import RunRefusedError

    h = harness.make(tmp_path, mode="live", responder=fake_responder)
    await run_lesson(LESSON, RunOptions(sample=5), h.deps)
    h.deps.mode = "fake"
    with pytest.raises(RunRefusedError, match="--force"):
        await run_lesson(LESSON, RunOptions(sample=5), h.deps)


async def test_a_live_run_replaces_fake_records(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder)
    await run_lesson(LESSON, RunOptions(sample=5), h.deps)
    h.deps.mode = "live"
    summary = await run_lesson(LESSON, RunOptions(sample=5), h.deps)
    assert [v.measured for v in summary.variants] == [5, 5]


async def test_export_refuses_a_lesson_missing_from_the_catalog(tmp_path: Path) -> None:
    h = harness.make(tmp_path, responder=fake_responder, lesson_ids=("other-lesson",))
    await run_lesson(LESSON, RunOptions(), h.deps)
    report = export_lesson(LESSON, h.deps, h.io)
    assert _codes(report) == [codes.UNKNOWN_LESSON]
    assert not (tmp_path / "lessons" / "toy-lesson.json").exists()
