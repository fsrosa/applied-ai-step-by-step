"""GatewayDeepEvalModel: every DeepEval call is a metered gateway chat (no outbound sockets)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest
from pydantic import BaseModel

from lab.lesson_api import DatasetInfo, FnVariant, InlineDataset, LessonModule, RunContext
from lab.lessons.evals_llm_judge_ci import fake_responder
from lab.lessons.evals_llm_judge_ci.dataset import ArticleSample, parse_rows
from lab.lessons.evals_llm_judge_ci.deepeval_model import (
    GatewayDeepEvalModel,
    JudgeFormatError,
    strict_schema,
)
from lab.lessons.evals_llm_judge_ci.scoring import JudgedItem, JudgeOutput, score
from lab.lessons.evals_llm_judge_ci.variants import judge_faithfulness, judge_naive, judge_rubric
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.lessons.evals_llm_judge_ci.fixtures import fixture_rows

type JudgeFn = Callable[[ArticleSample, RunContext, None], Awaitable[JudgeOutput]]


class _Box(BaseModel):
    value: int = 0
    name: str = "x"


def test_strict_schema_requires_every_property_and_forbids_extras() -> None:
    schema = strict_schema(_Box.model_json_schema())
    assert schema["required"] == ["value", "name"]
    assert schema["additionalProperties"] is False
    assert "default" not in schema["properties"]["value"]


def _samples() -> tuple[ArticleSample, ...]:
    return tuple(parse_rows(fixture_rows())[:1])


def _lesson(
    fn: JudgeFn, expected_calls: float, *, variant_id: str = "v"
) -> LessonModule[ArticleSample, JudgeOutput, None]:
    info = DatasetInfo(
        name="fixture",
        url="https://example.com",
        license="MIT",
        revision="test",
        subset="1",
        redistributable=True,
    )
    return LessonModule(
        id="evals-llm-judge-ci-adapter-test",
        roles=frozenset({"judge", "generator"}),
        dataset=InlineDataset(info=info, samples=_samples()),
        default_sample=1,
        sample_seed=1,
        stratify=False,
        variants=[
            FnVariant(
                id=variant_id,
                version="1",
                output_type=JudgeOutput,
                fn=fn,
                expected_calls=expected_calls,
            )
        ],
        score=score,
        metrics=[],
        build_lesson=lambda _r: (_ for _ in ()).throw(AssertionError("unused")),
        fake_responder=fake_responder,
    )


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
async def test_naive_and_deepeval_judges_run_on_the_fake_gateway(tmp_path: Path) -> None:
    h = harness.make(
        tmp_path, responder=fake_responder, lesson_ids=("evals-llm-judge-ci-adapter-test",)
    )
    for fn, calls in (
        (judge_naive, 2.0),
        (judge_faithfulness, 6.0),
        (judge_rubric, 2.0),
    ):
        h.gateway.requests.clear()
        summary = await run_lesson(
            _lesson(fn, calls, variant_id=fn.__name__), RunOptions(sample=1), h.deps
        )
        assert summary.status == "complete"
        judged = [r for r in h.gateway.requests if r.role == "judge"]
        assert len(judged) >= int(calls)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
async def test_malformed_judge_json_becomes_a_format_error(tmp_path: Path) -> None:
    h = harness.make(
        tmp_path,
        responder=lambda _req: "{not-json",
        lesson_ids=("evals-llm-judge-ci-adapter-test",),
    )

    async def run(sample: ArticleSample, ctx: RunContext, _: None) -> JudgeOutput:
        model = GatewayDeepEvalModel(ctx)
        with pytest.raises(JudgeFormatError):
            await model.a_generate("prompt", schema=_Box)
        return JudgeOutput(
            items=[
                JudgedItem(
                    summary_id="x",
                    label="faithful",
                    consistency=5.0,
                    summary="s",
                    verdict_unfaithful=False,
                )
            ]
        )

    summary = await run_lesson(_lesson(run, 1.0), RunOptions(sample=1), h.deps)
    assert summary.status == "complete"
