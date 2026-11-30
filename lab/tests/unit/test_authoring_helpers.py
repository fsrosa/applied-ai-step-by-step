"""EXT-19: prose helpers for diagnostics, params and noisy differences."""

from __future__ import annotations

import datetime as dt

from lesson_contract import DatasetRef, MetricDef, ModelRef, Provenance

from lab.authoring import differs, fmt_diag, fmt_param, interval, wilson_halfwidth
from lab.domain.types import LessonResults, RunConfig, RunManifest, VariantResult
from tests.builders import PRICING

PROV = Provenance(
    placeholder=True,
    run_date=dt.date(2026, 11, 30),
    lab_commit="a" * 40,
    models=[ModelRef(role="generator", name="deepseek-v4.1-flash")],
    datasets=[
        DatasetRef(
            name="toy",
            url="https://example.com",
            license="MIT",
            sample_size=40,
            revision="r",
        )
    ],
)


def _results(
    *,
    a_metric: float,
    b_metric: float,
    a_interval: list[float] | None,
    b_interval: list[float] | None,
    params: dict[str, object] | None = None,
) -> LessonResults:
    def variant(vid: str, value: float, bounds: list[float] | None, n: int = 40) -> VariantResult:
        config = RunConfig(
            lesson_id="l",
            variant_id=vid,
            variant_version="1",
            variant_params=dict(params or {}),
            roles={"generator": "chat-small"},
            upstreams={"chat-small": "deepseek-v4.1-flash"},
            dataset_revision="r",
            sample_seed=1,
            stratify=False,
            concurrency=1,
        )
        manifest = RunManifest(
            config=config,
            config_hash="h",
            mode="fake",
            lab_commit="a" * 40,
            dirty=False,
            started_at=dt.datetime(2026, 11, 30, tzinfo=dt.UTC),
            status="complete",
            pricing_version=PRICING.version,
            variant_source_digest="d",
            sample_ids=[f"s{i}" for i in range(n)],
        )
        return VariantResult(
            variant_id=vid,
            sample_size=n,
            metrics={"recall": value},
            diagnostics={"intervals": {"recall": bounds}, "latency_p50": 120.0},
            manifest=manifest,
            records=[],
        )

    return LessonResults(
        lesson_id="l",
        variants={
            "a": variant("a", a_metric, a_interval),
            "b": variant("b", b_metric, b_interval),
        },
        provenance=PROV,
        metrics=[
            MetricDef(
                id="recall",
                label="Recall",
                description="Recall",
                format="percent",
                precision=0,
                better="up",
            )
        ],
    )


def test_differs_says_inside_the_noise_when_intervals_overlap() -> None:
    results = _results(
        a_metric=0.50, b_metric=0.52, a_interval=[0.40, 0.60], b_interval=[0.42, 0.62]
    )
    text = differs(results, "recall", "a", "b")
    assert "inside the noise" in text


def test_fmt_param_reads_the_recorded_config() -> None:
    results = _results(
        a_metric=0.5,
        b_metric=0.5,
        a_interval=None,
        b_interval=None,
        params={"timeout_s": 2},
    )
    assert fmt_param(results, "a", "timeout_s", unit="s") == "2 s"


def test_fmt_diag_uses_contract_formatting() -> None:
    results = _results(a_metric=0.5, b_metric=0.5, a_interval=None, b_interval=None)
    assert fmt_diag(results, "a", "latency_p50", format="duration_ms", precision=0) == "120 ms"
    assert interval(results, "a", "recall") is None
    results.variants["a"].diagnostics["intervals"] = {"recall": [0.4, 0.6]}
    assert wilson_halfwidth(results, "a", "recall") == "±10 points"
