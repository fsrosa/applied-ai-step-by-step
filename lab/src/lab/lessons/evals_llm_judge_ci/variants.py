"""Six measured variants: three judges calibrated on human labels, then the summarizer under
test (prompt v1, prompt v2, and an unchanged rerun of v1) judged by the rubric judge."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Sequence

from lab.authoring import truncate_payload
from lab.lesson_api import JSON, CallEstimate, FnVariant, Message, RunContext
from lab.lessons.evals_llm_judge_ci import templates as t
from lab.lessons.evals_llm_judge_ci.dataset import ArticleSample, LabeledSummary
from lab.lessons.evals_llm_judge_ci.deepeval_model import (
    JudgeFormatError,
    faithfulness_metric,
    rubric_metric,
)
from lab.lessons.evals_llm_judge_ci.prompts import PROMPTS
from lab.lessons.evals_llm_judge_ci.scoring import JudgedItem, JudgeOutput, SutOutput

RUBRIC_VERSION = "1"
RUBRIC_REF = f"judge_rubric@{RUBRIC_VERSION}"
FAITHFULNESS_INPUT = "Summarize the news article."
SUMMARY_MAX_TOKENS = 400
_JUDGE_ERRORS = (JudgeFormatError, ValueError, KeyError)


def _error(exc: Exception) -> str:
    return f"{type(exc).__name__}: {exc}"[:200]


# --- Judges -------------------------------------------------------------------------------


async def _naive_verdict(article: str, summary: str, ctx: RunContext) -> tuple[bool, str]:
    prompt = t.NAIVE_PROMPT.format(article=article, summary=summary)
    result = await ctx.chat(
        "judge", [Message(role="user", content=prompt)], response_format=t.NAIVE_FORMAT
    )
    data = json.loads(result.content or "")
    if not isinstance(data, dict) or not isinstance(data.get("faithful"), bool):
        raise JudgeFormatError(f"not a verdict: {truncate_payload(result.content or '', 80)}")
    return (not data["faithful"]), "faithful" if data["faithful"] else "not faithful"


async def _faithfulness_verdict(
    article: str, summary: str, ctx: RunContext
) -> tuple[bool, float, str]:
    from deepeval.test_case import LLMTestCase

    metric = faithfulness_metric(ctx, t.FAITHFULNESS_PASS)
    case = LLMTestCase(input=FAITHFULNESS_INPUT, actual_output=summary, retrieval_context=[article])
    value = float(await metric.a_measure(case, _show_indicator=False))
    claims = len(metric.claims)
    contradicted = sum(1 for v in metric.verdicts if v.verdict.strip().lower() == "no")
    return value < t.FAITHFULNESS_PASS, value, f"{claims} claims, {contradicted} contradicted"


async def _rubric_verdict(article: str, summary: str, ctx: RunContext) -> tuple[bool, float, str]:
    from deepeval.test_case import LLMTestCase

    metric = rubric_metric(ctx, t.RUBRIC_CRITERIA, t.RUBRIC_STEPS, t.RUBRIC_BANDS, t.RUBRIC_PASS)
    value = float(
        await metric.a_measure(
            LLMTestCase(input=article, actual_output=summary), _show_indicator=False
        )
    )
    reason = truncate_payload(str(metric.reason or ""), 90)
    return value < t.RUBRIC_PASS, value, f"score {value * 10:g}/10: {reason}"


async def _judge_item(kind: str, article: str, item: LabeledSummary, ctx: RunContext) -> JudgedItem:
    out = JudgedItem(
        summary_id=item.summary_id,
        label=item.label,
        consistency=item.consistency,
        summary=item.text,
        verdict_unfaithful=None,
    )
    try:
        if kind == "naive":
            unfaithful, detail = await _naive_verdict(article, item.text, ctx)
            return out.model_copy(update={"verdict_unfaithful": unfaithful, "detail": detail})
        verdict = _faithfulness_verdict if kind == "faithfulness" else _rubric_verdict
        unfaithful, value, detail = await verdict(article, item.text, ctx)
    except _JUDGE_ERRORS as exc:
        return out.model_copy(update={"error": _error(exc)})
    return out.model_copy(
        update={"verdict_unfaithful": unfaithful, "score": value, "detail": detail}
    )


async def _judge_pair(kind: str, s: ArticleSample, ctx: RunContext) -> JudgeOutput:
    items = await asyncio.gather(*(_judge_item(kind, s.article, i, ctx) for i in s.items))
    return JudgeOutput(items=list(items))


async def judge_naive(s: ArticleSample, ctx: RunContext, _: None) -> JudgeOutput:
    return await _judge_pair("naive", s, ctx)


async def judge_faithfulness(s: ArticleSample, ctx: RunContext, _: None) -> JudgeOutput:
    return await _judge_pair("faithfulness", s, ctx)


async def judge_rubric(s: ArticleSample, ctx: RunContext, _: None) -> JudgeOutput:
    return await _judge_pair("rubric", s, ctx)


# --- System under test ----------------------------------------------------------------------


def lead_sentence(article: str) -> str:
    text = " ".join(article.split())
    if text.startswith("(CNN)"):
        text = text[len("(CNN)") :].lstrip()
    end = text.find(". ")
    return truncate_payload(text if end < 0 else text[: end + 1])


async def _summarize_and_judge(prompt: str, s: ArticleSample, ctx: RunContext) -> SutOutput:
    result = await ctx.chat(
        "generator",
        [Message(role="system", content=prompt), Message(role="user", content=s.article)],
        max_tokens=SUMMARY_MAX_TOKENS,
    )
    summary = (result.content or "").strip()
    out = SutOutput(
        lead=lead_sentence(s.article),
        summary=summary,
        words=len(summary.split()),
        verdict_unfaithful=None,
    )
    if not summary:
        return out.model_copy(update={"error": "empty summary"})
    async with ctx.unmeasured():
        try:
            unfaithful, value, detail = await _rubric_verdict(s.article, summary, ctx)
        except _JUDGE_ERRORS as exc:
            return out.model_copy(update={"error": _error(exc)})
    return out.model_copy(
        update={"verdict_unfaithful": unfaithful, "score": value, "detail": detail}
    )


async def sut_v1(s: ArticleSample, ctx: RunContext, _: None) -> SutOutput:
    return await _summarize_and_judge(PROMPTS["v1"], s, ctx)


async def sut_v2(s: ArticleSample, ctx: RunContext, _: None) -> SutOutput:
    return await _summarize_and_judge(PROMPTS["v2"], s, ctx)


# --- Estimates (tokens per call; calibrated by a 1-article probe) ---------------------------


def _tok(text: str) -> int:
    return int(len(text.split()) * 1.35) + 1


def _naive_estimate(s: ArticleSample) -> Sequence[CallEstimate]:
    return [CallEstimate(_tok(s.article) + _tok(i.text) + 90, 8, "judge") for i in s.items]


def _faithfulness_estimate(s: ArticleSample) -> Sequence[CallEstimate]:
    out: list[CallEstimate] = []
    for i in s.items:
        out += [
            CallEstimate(_tok(s.article) + 450, 250, "judge"),  # truths
            CallEstimate(_tok(i.text) + 450, 90, "judge"),  # claims
            CallEstimate(900, 120, "judge"),  # verdicts
        ]
    return out


def _rubric_call(article: str, summary_tokens: int) -> CallEstimate:
    return CallEstimate(_tok(article) + summary_tokens + 550, 80, "judge")


def _rubric_estimate(s: ArticleSample) -> Sequence[CallEstimate]:
    return [_rubric_call(s.article, _tok(i.text)) for i in s.items]


def _sut_estimate(summary_tokens: int) -> Callable[[ArticleSample], Sequence[CallEstimate]]:
    def estimate(s: ArticleSample) -> Sequence[CallEstimate]:
        return [
            CallEstimate(_tok(s.article) + 40, summary_tokens, "generator"),
            _rubric_call(s.article, summary_tokens),
        ]

    return estimate


SUT_PARAMS: dict[str, JSON] = {"judge": RUBRIC_REF, "max_tokens": SUMMARY_MAX_TOKENS}

VARIANTS = [
    FnVariant(
        id="judge_naive",
        version="1",
        output_type=JudgeOutput,
        fn=judge_naive,
        expected_calls=2,
        estimate_fn=_naive_estimate,
    ),
    FnVariant(
        id="judge_faithfulness",
        version="1",
        output_type=JudgeOutput,
        fn=judge_faithfulness,
        params={"deepeval": "FaithfulnessMetric", "threshold": t.FAITHFULNESS_PASS},
        expected_calls=6,
        estimate_fn=_faithfulness_estimate,
    ),
    FnVariant(
        id="judge_rubric",
        version=RUBRIC_VERSION,
        output_type=JudgeOutput,
        fn=judge_rubric,
        params={"deepeval": "GEval", "threshold": t.RUBRIC_PASS, "logprobs": False},
        expected_calls=2,
        estimate_fn=_rubric_estimate,
    ),
    FnVariant(
        id="sut_v1",
        version="1",
        output_type=SutOutput,
        fn=sut_v1,
        params={**SUT_PARAMS, "prompt": "v1"},
        expected_calls=2,
        estimate_fn=_sut_estimate(90),
    ),
    FnVariant(
        id="sut_v2",
        version="1",
        output_type=SutOutput,
        fn=sut_v2,
        params={**SUT_PARAMS, "prompt": "v2"},
        expected_calls=2,
        estimate_fn=_sut_estimate(140),
    ),
    FnVariant(
        id="sut_v1_rerun",
        version="1",
        output_type=SutOutput,
        fn=sut_v1,
        params={**SUT_PARAMS, "prompt": "v1", "replicate": 2},
        expected_calls=2,
        estimate_fn=_sut_estimate(90),
    ),
]
