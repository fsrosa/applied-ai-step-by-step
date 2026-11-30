import datetime as dt

from lesson_contract import DatasetRef, ModelRef

from lab.domain import issues as codes
from lab.domain.gateway import GatewayExpectations
from lab.domain.provenance import build_provenance, is_placeholder, models_used
from lab.domain.types import CallRecord, LessonResults, RunManifest, VariantResult
from lab.domain.verification import (
    ClaimCheck,
    HealthThresholds,
    check_claims,
    commit_issues,
    gateway_issues,
    pricing_issues,
    run_health_issues,
    run_presence_issues,
    staleness_issues,
    verify_measured_numbers,
)
from tests import lesson_builder
from tests.builders import PRICING, call, manifest, sample

DATASET = DatasetRef(
    name="BFCL v3",
    url="https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard",
    license="Apache-2.0",
    sample_size=100,
    revision="61fc0608cfd831fcfbbaa676ebdfef0ed963eeda",
)
MODELS = [ModelRef(role="generator", name="deepseek-v4.1-flash")]


class TestPlaceholderRule:
    def test_all_live_clean_complete_runs_are_real_numbers(self) -> None:
        assert not is_placeholder([manifest(), manifest()])

    def test_any_fake_replay_dirty_or_aborted_run_makes_a_placeholder(self) -> None:
        assert is_placeholder([manifest(), manifest(mode="fake")])
        assert is_placeholder([manifest(mode="replay")])
        assert is_placeholder([manifest(dirty=True)])
        assert is_placeholder([manifest(status="aborted")])


class TestProvenance:
    def test_run_date_is_the_latest_finish_and_commit_is_the_latest_runs(self) -> None:
        early = manifest(commit="b" * 40, finished=dt.datetime(2026, 11, 28, tzinfo=dt.UTC))
        late = manifest(commit="c" * 40, finished=dt.datetime(2026, 11, 29, tzinfo=dt.UTC))
        prov = build_provenance([early, late], MODELS, [DATASET], ["Prices: 2026-11-30."])
        assert prov.run_date == dt.date(2026, 11, 29)
        assert prov.lab_commit == "c" * 40
        assert prov.notes == "Prices: 2026-11-30."

    def test_models_are_upstream_ids_by_role_never_aliases(self) -> None:
        records = [
            sample(
                "a",
                calls=[
                    call(),
                    call(role="embedder", kind="embed", alias="embed", model="bge-m3"),
                    call(role="judge", alias="judge", model="gpt-6-luna"),
                ],
            )
        ]
        refs = models_used(records, [manifest()], {"generator", "embedder"})
        assert [(m.role, m.name) for m in refs] == [
            ("embedder", "bge-m3"),
            ("generator", "deepseek-v4.1-flash"),
        ]

    def test_a_role_used_only_in_prepare_comes_from_the_run_config(self) -> None:
        m = manifest(
            roles={"generator": "chat-small", "embedder": "embed"},
            upstreams={"chat-small": "deepseek-v4.1-flash", "embed": "bge-m3"},
        )
        refs = models_used([sample("a")], [m], {"generator", "embedder"})
        assert ("embedder", "bge-m3") in [(r.role, r.name) for r in refs]


class TestRunIssues:
    def test_missing_run_says_run_it_first(self) -> None:
        [issue] = run_presence_issues("json_mode", None, [])
        assert issue.code == codes.RUN_MISSING and "run it first" in issue.message

    def test_incomplete_run_is_missing(self) -> None:
        m = manifest(status="aborted", sample_ids=["a", "b"])
        [issue] = run_presence_issues("json_mode", m, [sample("a")])
        assert "1 of 2 samples missing" in issue.message

    def test_complete_run_passes(self) -> None:
        assert run_presence_issues("v", manifest(sample_ids=["a"]), [sample("a")]) == []

    def test_changed_source_without_version_bump_blocks_unless_allowed(self) -> None:
        [issue] = staleness_issues("v", manifest(digest="old"), "new")
        assert issue.code == codes.RUN_STALE and issue.blocking
        [allowed] = staleness_issues("v", manifest(digest="old"), "new", allow=True)
        assert not allowed.blocking
        assert staleness_issues("v", manifest(digest="same"), "same") == []

    def test_mixed_commits_block_and_dirty_live_runs_warn(self) -> None:
        found = commit_issues(
            {"a": manifest(commit="1" * 40), "b": manifest(commit="2" * 40, dirty=True)}
        )
        assert [(i.code, i.blocking) for i in found] == [
            (codes.MIXED_COMMITS, True),
            (codes.DIRTY_RUN, False),
        ]

    def test_any_crash_blocks_export(self) -> None:
        records = [sample("a"), sample("b", status="crash", error="KeyError('name')")]
        [issue] = run_health_issues("v", records, HealthThresholds())
        assert issue.code == codes.RUN_UNHEALTHY and "KeyError" in issue.message

    def test_transport_errors_above_threshold_after_20_samples_block(self) -> None:
        records = [sample(f"s{i}") for i in range(18)] + [
            sample("t1", status="transport_error"),
            sample("t2", status="transport_error"),
        ]
        [issue] = run_health_issues("v", records, HealthThresholds())
        assert "10.0%" in issue.message
        assert run_health_issues("v", records[:19], HealthThresholds()) == []

    def test_fallback_served_call_blocks_unless_declared(self) -> None:
        records = [sample("a", calls=[call(model="muse-wonder-1.0")])]
        [issue] = gateway_issues("v", manifest(), records)
        assert issue.code == codes.MODEL_MISMATCH

    def test_declared_fallback_on_a_covered_call_passes(self) -> None:
        records = [sample("a", calls=[_fallback(covered=True, attempted=1)])]
        assert gateway_issues("v", _demo(), records, FALLBACK) == []

    def test_fallback_to_an_undeclared_model_fails_export_with_e11(self) -> None:
        stray = _fallback(covered=True, attempted=1).model_copy(update={"upstream_model": "x"})
        [issue] = gateway_issues("v", _demo(), [sample("a", calls=[stray])], FALLBACK)
        assert issue.code == codes.MODEL_MISMATCH

    def test_fallback_without_attempted_fallbacks_header_fails_e11(self) -> None:
        records = [sample("a", calls=[_fallback(covered=True, attempted=0)])]
        [issue] = gateway_issues("v", _demo(), records, FALLBACK)
        assert issue.code == codes.MODEL_MISMATCH

    def test_uncovered_classifier_call_in_a_demo_variant_stays_strict(self) -> None:
        records = [sample("a", calls=[_fallback(covered=False, attempted=1)])]
        [issue] = gateway_issues("v", _demo(), records, FALLBACK)
        assert issue.code == codes.MODEL_MISMATCH

    def test_gateway_cache_hit_blocks_unless_declared(self) -> None:
        records = [sample("a", calls=[call(cache_hit=True)])]
        [issue] = gateway_issues("v", manifest(), records)
        assert issue.code == codes.GATEWAY_CACHE_HIT

    def test_cache_hit_in_the_lab_namespace_passes(self) -> None:
        hit = call(cache_hit=True).model_copy(
            update={"covered": True, "cache_namespace": "lab-0123456789abcdef"}
        )
        assert gateway_issues("v", manifest(), [sample("a", calls=[hit])], CACHE) == []

    def test_cache_hit_without_the_lab_namespace_fails_e12(self) -> None:
        for namespace in (None, "lab-someotherrun"):
            hit = call(cache_hit=True).model_copy(
                update={"covered": True, "cache_namespace": namespace}
            )
            [issue] = gateway_issues("v", manifest(), [sample("a", calls=[hit])], CACHE)
            assert issue.code == codes.GATEWAY_CACHE_HIT

    def test_unpriced_model_is_reported(self) -> None:
        [issue] = pricing_issues("v", [sample("a", calls=[call(model="kimi-k3.1-pro")])], PRICING)
        assert issue.code == codes.PRICING_MISSING and "kimi-k3.1-pro" in issue.message


def _results(baseline: dict[str, float | None], improved: dict[str, float | None]) -> LessonResults:
    prov = build_provenance([manifest()], MODELS, [DATASET], [])
    return LessonResults(
        lesson_id="toy-lesson",
        variants={
            v: VariantResult(
                variant_id=v, sample_size=100, metrics=m, manifest=manifest(), records=[]
            )
            for v, m in (("baseline", baseline), ("improved", improved))
        },
        provenance=prov,
    )


MEASURED_BASE: dict[str, float | None] = {"success_rate": 0.62, "latency_p50_ms": 840.0}
MEASURED_IMPROVED: dict[str, float | None] = {"success_rate": 0.118, "latency_p50_ms": 910.0}


class TestMeasuredNumbers:
    def test_numbers_taken_from_results_pass(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        lesson = lesson_builder.lesson(
            results.provenance,
            baseline=MEASURED_BASE,
            improved=MEASURED_IMPROVED,
            baseline_n=100,
            improved_n=100,
        )
        assert verify_measured_numbers(lesson, results) == []

    def test_a_hand_typed_number_is_refused_naming_step_metric_and_values(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        typed: dict[str, float | None] = {**MEASURED_IMPROVED, "success_rate": 0.12}
        lesson = lesson_builder.lesson(
            results.provenance,
            baseline=MEASURED_BASE,
            improved=typed,
            baseline_n=100,
            improved_n=100,
        )
        [issue] = verify_measured_numbers(lesson, results)
        assert issue.code == codes.NUMBER_NOT_MEASURED
        assert (
            "'improved'" in issue.message and "0.12" in issue.message and "0.118" in issue.message
        )

    def test_a_wrong_sample_size_is_refused(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        lesson = lesson_builder.lesson(
            results.provenance,
            baseline=MEASURED_BASE,
            improved=MEASURED_IMPROVED,
            baseline_n=200,
            improved_n=100,
        )
        [issue] = verify_measured_numbers(lesson, results)
        assert "sample size 200" in issue.message

    def test_self_built_provenance_is_refused(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        own = results.provenance.model_copy(update={"placeholder": False, "lab_commit": "f" * 40})
        lesson = lesson_builder.lesson(
            own, baseline=MEASURED_BASE, improved=MEASURED_IMPROVED, baseline_n=100, improved_n=100
        )
        assert [i.code for i in verify_measured_numbers(lesson, results)] == [
            codes.PROVENANCE_ALTERED
        ]


class TestClaims:
    def test_a_claim_that_no_longer_holds_fails_by_name(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        claim = ClaimCheck(
            "the technique raises success",
            lambda r: (
                (r.variants["improved"].metrics["success_rate"] or 0)
                > (r.variants["baseline"].metrics["success_rate"] or 0)
            ),
        )
        [issue] = check_claims([claim], results)
        assert issue.code == codes.CLAIM_FAILED and "the technique raises success" in issue.message

    def test_a_claim_that_crashes_is_a_failed_claim(self) -> None:
        results = _results(MEASURED_BASE, MEASURED_IMPROVED)
        claim = ClaimCheck("uses a missing variant", lambda r: r.variants["nope"].sample_size > 0)
        [issue] = check_claims([claim], results)
        assert "could not be evaluated" in issue.message


FALLBACK = GatewayExpectations(fallback_to=frozenset({"chat-small-backup"}), errors_as_data=True)
CACHE = GatewayExpectations(cache=True)


def _demo() -> RunManifest:
    return manifest(
        roles={"broken": "demo-broken-primary"},
        upstreams={
            "demo-broken-primary": "deepseek-v4.1-flash",
            "chat-small-backup": "google/gemini-3.1-flash-lite",
        },
    )


def _fallback(*, covered: bool, attempted: int) -> CallRecord:
    return call(alias="demo-broken-primary", model="google/gemini-3.1-flash-lite").model_copy(
        update={"covered": covered, "attempted_fallbacks": attempted}
    )
