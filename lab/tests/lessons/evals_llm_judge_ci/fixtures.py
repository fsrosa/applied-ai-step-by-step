"""Committed SummEval subset and a synthetic LessonResults that satisfies claims C1-C8."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.types import LessonResults, SampleRecord, VariantResult
from lab.lessons.evals_llm_judge_ci.dataset import REVISION, SUBSET, parse_rows
from lab.lessons.evals_llm_judge_ci.metrics import METRICS
from lab.lessons.evals_llm_judge_ci.scoring import JudgedItem, JudgeOutput, SutOutput, score
from tests.builders import call, manifest, sample

FIXTURES = Path(__file__).parents[2] / "fixtures"
DATASET_DIR = FIXTURES / "datasets" / "evals-llm-judge-ci"
RESULTS_DIR = FIXTURES / "results" / "evals-llm-judge-ci"
ANCHOR_ID = "cnn-test-404f859482d47c127868964a9a39d1a7645dd2e9"
METRIC_DEFS = [spec.definition for spec in METRICS]


def fixture_rows() -> list[dict[str, Any]]:
    lines = (DATASET_DIR / "summeval_5.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def gate_verdicts() -> dict[str, dict[str, bool | None]]:
    raw: dict[str, dict[str, bool | None]] = json.loads(
        (RESULTS_DIR / "gate_verdicts.json").read_text()
    )
    return raw


class FixtureFiles:
    """A `DatasetFetcher` that serves the subset as the pinned parquet file."""

    def __init__(self, tmp: Path) -> None:
        self._tmp = tmp

    async def file(self, info: Any, filename: str) -> Path:
        import pyarrow as pa  # type: ignore[import-untyped]
        import pyarrow.parquet as pq  # type: ignore[import-untyped]

        path = self._tmp / "summeval.parquet"
        if not path.exists():
            pq.write_table(pa.Table.from_pylist(fixture_rows()), path)
        return path


def _judge_call(*, prompt: int = 1000, completion: int = 80) -> Any:
    return call(
        role="judge",
        alias="judge",
        model="gpt-6-luna",
        prompt=prompt,
        completion=completion,
        latency_ms=600.0,
    )


def _gen_call(*, prompt: int = 600, completion: int = 90) -> Any:
    return call(prompt=prompt, completion=completion, latency_ms=800.0)


def _article() -> Any:
    return parse_rows(fixture_rows())[0]


def _judge_record(
    sample_id: str,
    *,
    catch: bool,
    false_alarm: bool,
    summary_unf: str,
    detail: str,
    calls: int,
    score_value: float | None = None,
) -> SampleRecord:
    article = _article()
    out = JudgeOutput(
        items=[
            JudgedItem(
                summary_id=f"{sample_id}#f",
                label="faithful",
                consistency=5.0,
                summary="a faithful summary of the article .",
                verdict_unfaithful=false_alarm,
                score=score_value,
                detail="ok" if not false_alarm else "flagged",
            ),
            JudgedItem(
                summary_id=f"{sample_id}#u",
                label="unfaithful",
                consistency=1.0,
                summary=summary_unf,
                verdict_unfaithful=catch,
                score=score_value,
                detail=detail,
            ),
        ]
    )
    return sample(
        sample_id,
        scores=dict(score(article, out)),
        calls=[_judge_call() for _ in range(calls)],
    ).model_copy(update={"output": out.model_dump(mode="json")})


def _sut_record(
    sample_id: str,
    *,
    faithful: bool,
    summary: str,
    words: int,
    gen_completion: int,
    detail: str = "supported",
) -> SampleRecord:
    article = _article()
    out = SutOutput(
        lead="A North Pacific gray whale completed a record migration.",
        summary=summary,
        words=words,
        verdict_unfaithful=not faithful,
        score=0.9 if faithful else 0.4,
        detail=detail,
    )
    return sample(
        sample_id,
        scores=dict(score(article, out)),
        calls=[_gen_call(completion=gen_completion), _judge_call()],
    ).model_copy(update={"output": out.model_dump(mode="json")})


def _variant(
    variant_id: str, records: list[SampleRecord], metrics: dict[str, float | None]
) -> VariantResult:
    return VariantResult(
        variant_id=variant_id,
        sample_size=len(records),
        metrics=metrics,
        manifest=manifest(
            lesson_id="evals-llm-judge-ci",
            variant_id=variant_id,
            sample_ids=[r.sample_id for r in records],
        ),
        records=records,
    )


def synthetic_results() -> LessonResults:
    """Five-article synthetic run whose metrics and verdicts make C1-C8 hold."""
    # Calibration: naive misses some, faithfulness misses more (additions), rubric catches most.
    # Calls: naive 1/item, faithfulness 3/item, rubric 1/item.
    naive = [
        _judge_record(
            "a0",
            catch=True,
            false_alarm=False,
            summary_unf="sterling says he is the former female companion who has lost the .",
            detail="not faithful",
            calls=2,
        ),
        _judge_record(
            "a1",
            catch=False,
            false_alarm=False,
            summary_unf="the whale is russian for barbara from mexico records .",
            detail="faithful",
            calls=2,
        ),
        _judge_record(
            "a2",
            catch=True,
            false_alarm=True,
            summary_unf="dyke wants twelve home grown players .",
            detail="not faithful",
            calls=2,
        ),
        _judge_record(
            "a3",
            catch=False,
            false_alarm=False,
            summary_unf="henry says arsenal need four players .",
            detail="faithful",
            calls=2,
        ),
        _judge_record(
            "a4",
            catch=True,
            false_alarm=False,
            summary_unf="terry foul was not a foul .",
            detail="not faithful",
            calls=2,
        ),
    ]
    # catch 3/5 = 0.6, fa 1/5 = 0.2
    faith = [
        _judge_record(
            sid,
            catch=caught,
            false_alarm=False,
            summary_unf=f"addition not in source {sid}",
            detail="3 claims, 0 contradicted",
            calls=6,
            score_value=1.0 if not caught else 0.0,
        )
        for sid, caught in (("a0", True), ("a1", False), ("a2", False), ("a3", False), ("a4", True))
    ]
    # catch 2/5 = 0.4
    rubric = [
        _judge_record(
            sid,
            catch=True,
            false_alarm=False,
            summary_unf=f"unsupported {sid}",
            detail="score 2/10: unsupported addition",
            calls=2,
            score_value=0.2,
        )
        for sid in ("a0", "a1", "a2", "a3", "a4")
    ]
    # catch 5/5 = 1.0

    # SUT: enough pairs for McNemar to fail v2 (b=9,c=1) and pass A/A (b=1,c=1).
    v1_flags = [True] * 18 + [False, False]
    v2_flags = [False] * 9 + [True] * 9 + [False, True]  # b=9 (first 9), c=1 (last)
    aa_flags = list(v1_flags)
    aa_flags[0] = False
    aa_flags[18] = True

    def sut_records(flags: list[bool], *, engaging: bool) -> list[SampleRecord]:
        out = []
        for i, ok in enumerate(flags):
            summary = (
                "Engaging newsletter take with brief background on why it matters for sports."
                if engaging and not ok
                else "The article reports the main facts in three sentences."
            )
            out.append(
                _sut_record(
                    f"a{i}",
                    faithful=ok,
                    summary=summary,
                    words=28 if engaging else 12,
                    gen_completion=140 if engaging else 90,
                    detail="unsupported addition" if not ok else "supported",
                )
            )
        return out

    v1 = sut_records(v1_flags, engaging=False)
    v2 = sut_records(v2_flags, engaging=True)
    aa = sut_records(aa_flags, engaging=False)

    # Metrics (hand-set to match the records' aggregates for chips + claims).
    variants = {
        "judge_naive": _variant(
            "judge_naive",
            naive,
            {
                "catch_rate": 0.6,
                "false_alarm_rate": 0.2,
                "faithful_rate": None,
                "judge_calls_per_item": 1.0,
                "judge_cost_per_1k_usd": 0.12,
                "gen_cost_per_1k_usd": None,
            },
        ),
        "judge_faithfulness": _variant(
            "judge_faithfulness",
            faith,
            {
                "catch_rate": 0.4,
                "false_alarm_rate": 0.0,
                "faithful_rate": None,
                "judge_calls_per_item": 3.0,
                "judge_cost_per_1k_usd": 0.45,
                "gen_cost_per_1k_usd": None,
            },
        ),
        "judge_rubric": _variant(
            "judge_rubric",
            rubric,
            {
                "catch_rate": 1.0,
                "false_alarm_rate": 0.0,
                "faithful_rate": None,
                "judge_calls_per_item": 1.0,
                "judge_cost_per_1k_usd": 0.18,
                "gen_cost_per_1k_usd": None,
            },
        ),
        "sut_v1": _variant(
            "sut_v1",
            v1,
            {
                "catch_rate": None,
                "false_alarm_rate": None,
                "faithful_rate": 0.9,
                "judge_calls_per_item": 1.0,
                "judge_cost_per_1k_usd": 0.18,
                "gen_cost_per_1k_usd": 0.10,
            },
        ),
        "sut_v2": _variant(
            "sut_v2",
            v2,
            {
                "catch_rate": None,
                "false_alarm_rate": None,
                "faithful_rate": 0.5,
                "judge_calls_per_item": 1.0,
                "judge_cost_per_1k_usd": 0.18,
                "gen_cost_per_1k_usd": 0.16,
            },
        ),
        "sut_v1_rerun": _variant(
            "sut_v1_rerun",
            aa,
            {
                "catch_rate": None,
                "false_alarm_rate": None,
                "faithful_rate": 0.9,
                "judge_calls_per_item": 1.0,
                "judge_cost_per_1k_usd": 0.18,
                "gen_cost_per_1k_usd": 0.10,
            },
        ),
    }
    return LessonResults(
        lesson_id="evals-llm-judge-ci",
        variants=variants,
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            models=[
                ModelRef(role="generator", name="deepseek-v4.1-flash"),
                ModelRef(role="judge", name="gpt-6-luna"),
            ],
            datasets=[
                DatasetRef(
                    name="SummEval (Fabbri et al., 2021), MTEB copy",
                    url="https://huggingface.co/datasets/mteb/summeval",
                    license="MIT",
                    revision=REVISION,
                    subset=SUBSET,
                    sample_size=5,
                )
            ],
            notes="Synthetic fixture for unit tests. Label cut 5.0 vs <= 3.0 disclosed.",
        ),
        metrics=METRIC_DEFS,
    )
