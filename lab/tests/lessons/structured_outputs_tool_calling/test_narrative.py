"""Claims and build_lesson against a synthetic results fixture."""

from __future__ import annotations

import datetime as dt

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.structured_outputs_tool_calling.metrics import METRICS
from lab.lessons.structured_outputs_tool_calling.narrative import CLAIMS, build_lesson
from lab.lessons.structured_outputs_tool_calling.outputs import Attempt, CallOutput
from lab.lessons.structured_outputs_tool_calling.validation import Call
from tests.builders import manifest


def _metrics(**overrides: float) -> dict[str, float | None]:
    base = {
        "parse_failure_rate": 0.0,
        "schema_violation_rate": 0.0,
        "success_rate": 0.8,
        "latency_p50_ms": 800.0,
        "tokens_per_request": 400.0,
        "cost_per_1k_usd": 0.10,
        "llm_calls_per_request": 1.0,
    }
    base.update(overrides)
    return base


def _record(sample_id: str, out: CallOutput, **scores: object) -> SampleRecord:
    return SampleRecord(
        sample_id=sample_id,
        stratum="simple" if sample_id.startswith("simple") else "multiple",
        status="ok",
        output=out.model_dump(mode="json"),
        scores=scores,  # type: ignore[arg-type]
    )


QUESTION = (
    "Predict whether a person with weight 150lbs and height 5ft 10in who is lightly"
    " active will get type 2 diabetes."
)


def _results() -> LessonResults:
    # Fixture mirrors the live chat-small story: structured JSON is already clean;
    # the measurable win is the tool shortlist cutting a large toolset.
    variants_metrics = {
        "prompt_only": _metrics(parse_failure_rate=0.0, success_rate=0.98, tokens_per_request=325),
        "json_mode": _metrics(
            parse_failure_rate=0.0,
            schema_violation_rate=0.0,
            success_rate=0.97,
            tokens_per_request=323,
        ),
        "validate_retry": _metrics(
            schema_violation_rate=0.0,
            success_rate=0.98,
            llm_calls_per_request=1.0,
            latency_p50_ms=1580,
        ),
        "strict_validated": _metrics(
            schema_violation_rate=0.0,
            success_rate=0.90,
            llm_calls_per_request=1.0,
            tokens_per_request=327,
        ),
        "native_tools_5": _metrics(
            success_rate=0.97,
            tokens_per_request=1_375,
            cost_per_1k_usd=0.37,
            llm_calls_per_request=2.0,
        ),
        "native_tools_48": _metrics(
            success_rate=0.89,
            tokens_per_request=7_000,
            cost_per_1k_usd=1.20,
            llm_calls_per_request=2.0,
            latency_p50_ms=6850,
        ),
        "tool_shortlist_6": _metrics(
            success_rate=0.90,
            tokens_per_request=1_500,
            cost_per_1k_usd=0.36,
            llm_calls_per_request=2.0,
        ),
    }
    diabetes_bad = CallOutput(
        attempts=[
            Attempt(
                raw='```json\n{"name":"diabetes_prediction"}\n```',
                parse_error="JSONDecodeError: Expecting value",
            )
        ],
        call=None,
        question=QUESTION,
    )
    diabetes_off = CallOutput(
        attempts=[
            Attempt(
                raw=(
                    '{"name":"diabetes_prediction","arguments":{"weight":150,"height":70,'
                    '"activity_level":"lightly-active"}}'
                ),
                violations=["activity_level: Input should be ..."],
            )
        ],
        call=Call(
            name="diabetes_prediction",
            arguments={"weight": 150, "height": 70, "activity_level": "lightly-active"},
        ),
        question=QUESTION,
    )
    diabetes_retry = CallOutput(
        attempts=[
            Attempt(
                raw=diabetes_off.final.raw,
                violations=["activity_level: Input should be 'sedentary', 'lightly active', …"],
            ),
            Attempt(
                raw=(
                    '{"name":"diabetes_prediction","arguments":{"weight":150,"height":70,'
                    '"activity_level":"lightly active"}}'
                ),
                violations=[],
            ),
        ],
        call=Call(
            name="diabetes_prediction",
            arguments={"weight": 150, "height": 70, "activity_level": "lightly active"},
        ),
        question=QUESTION,
        json_schema_accepted=True,
    )
    capital = CallOutput(
        attempts=[Attempt(raw='country_info.capital({"country": "Brazil"})', violations=[])],
        call=Call(name="country_info.capital", arguments={"country": "Brazil"}),
        question="What is the capital of Brazil?",
        tools=["country_info.capital", "a", "b", "c", "d"],
        shortlist=[
            "country_info.capital",
            "country_info.largest_city",
            "country_info.population",
            "x",
            "y",
            "z",
        ],
        answer="Brasília",
        json_schema_accepted=True,
    )

    def scores(**kw: object) -> dict[str, object]:
        return kw

    records = {
        "prompt_only": [
            _record(
                "simple_61",
                diabetes_bad,
                **scores(
                    parsed=False,
                    off_spec=False,
                    correct=False,
                    retried=False,
                    shortlist_hit=None,
                    valid=None,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "json_mode": [
            _record(
                "simple_61",
                diabetes_off,
                **scores(
                    parsed=True,
                    off_spec=True,
                    correct=False,
                    retried=False,
                    shortlist_hit=None,
                    valid=False,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "validate_retry": [
            _record(
                "simple_61",
                diabetes_retry,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=True,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "strict_validated": [
            _record(
                "simple_61",
                diabetes_retry,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "native_tools_5": [
            _record(
                "simple_61",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "native_tools_48": [
            _record(
                "simple_61",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=None,
                    valid=True,
                ),
            ),
        ],
        "tool_shortlist_6": [
            _record(
                "simple_61",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=True,
                    valid=True,
                ),
            ),
            _record(
                "multiple_2",
                capital,
                **scores(
                    parsed=True,
                    off_spec=False,
                    correct=True,
                    retried=False,
                    shortlist_hit=True,
                    valid=True,
                ),
            ),
        ],
    }

    variants = {
        vid: VariantResult(
            variant_id=vid,
            sample_size=100,
            metrics=variants_metrics[vid],
            diagnostics={"cached_prompt_share": 0.35} if vid == "native_tools_48" else {},
            manifest=manifest(
                mode="fake",
                lesson_id="structured-outputs-tool-calling",
                variant_id=vid,
                sample_ids=["simple_61", "multiple_2"],
                roles={"generator": "chat-small", "embedder": "embed"},
                upstreams={
                    "chat-small": "deepseek-v4.1-flash",
                    "embed": "qwen3-embedding-8b",
                },
                dataset_revision="61fc0608cfd831fcfbbaa676ebdfef0ed963eeda",
            ),
            records=records[vid],
        )
        for vid in variants_metrics
    }
    return LessonResults(
        lesson_id="structured-outputs-tool-calling",
        variants=variants,
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="generator", name="deepseek-v4.1-flash"),
                ModelRef(role="embedder", name="qwen3-embedding-8b"),
            ],
            datasets=[
                DatasetRef(
                    name="Berkeley Function Calling Leaderboard (BFCL) v3",
                    url="https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard",
                    license="Apache-2.0",
                    revision="61fc0608cfd831fcfbbaa676ebdfef0ed963eeda",
                    subset="simple + multiple (stratified sample)",
                    sample_size=100,
                )
            ],
            notes="Synthetic fixture.",
        ),
        metrics=[s.definition for s in METRICS],
    )


def test_claims_hold_on_fixture() -> None:
    results = _results()
    for claim in CLAIMS:
        assert claim.holds(results), claim.description


def test_claims_fail_on_tampered_fixture() -> None:
    results = _results()
    broken = results.model_copy(deep=True)
    broken.variants["prompt_only"].metrics["parse_failure_rate"] = 0.50
    assert not CLAIMS[0].holds(broken)
    broken_tools = results.model_copy(deep=True)
    broken_tools.variants["native_tools_48"].metrics["tokens_per_request"] = 1_000
    assert not next(c for c in CLAIMS if "48 tools multiply" in c.description).holds(broken_tools)


def test_build_lesson_validates() -> None:
    results = _results()
    lesson = build_lesson(results)
    assert lesson.id == "structured-outputs-tool-calling"
    assert len(lesson.steps) == 8
    assert lesson.steps[0].chapter == "problem"
    assert lesson.steps[-1].chapter == "recap"
    assert any(s.in_production for s in lesson.steps)
    for s in lesson.steps:
        if s.measurement is None:
            continue
        variant = s.measurement.variant
        for mid, value in s.metrics.items():
            assert value == results.variants[variant].metrics[mid]
