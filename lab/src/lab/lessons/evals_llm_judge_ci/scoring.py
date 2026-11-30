"""Variant outputs and the pure `score`. Scores are counts (stored as floats) so aggregates can
pool items across articles: calibration variants judge two summaries per article."""

from __future__ import annotations

from pydantic import BaseModel

from lab.lesson_api import Scores
from lab.lessons.evals_llm_judge_ci.dataset import ArticleSample, Label


class JudgedItem(BaseModel):
    summary_id: str
    label: Label  # the human label
    consistency: float  # expert mean behind the label
    summary: str
    verdict_unfaithful: bool | None  # None: the judge returned no usable verdict
    score: float | None = None  # G-Eval normalized score or DeepEval faithfulness score
    detail: str | None = None  # short judge output for scene payloads (claims, rubric reason)
    error: str | None = None


class JudgeOutput(BaseModel):
    items: list[JudgedItem]


class SutOutput(BaseModel):
    lead: str  # the article's first sentence, for scene payloads
    summary: str
    words: int
    verdict_unfaithful: bool | None
    score: float | None = None
    detail: str | None = None
    error: str | None = None


def _calibration(out: JudgeOutput) -> Scores:
    unf = [i for i in out.items if i.label == "unfaithful" and i.verdict_unfaithful is not None]
    fa = [i for i in out.items if i.label == "faithful" and i.verdict_unfaithful is not None]
    return {
        "items": float(len(out.items)),
        "judge_errors": float(sum(1 for i in out.items if i.verdict_unfaithful is None)),
        "unf_judged": float(len(unf)),
        "unf_caught": float(sum(1 for i in unf if i.verdict_unfaithful)),
        "fa_judged": float(len(fa)),
        "fa_flagged": float(sum(1 for i in fa if i.verdict_unfaithful)),
    }


def _sut(out: SutOutput) -> Scores:
    verdict = out.verdict_unfaithful
    return {
        "items": 1.0,
        "judge_errors": 1.0 if verdict is None else 0.0,
        "faithful": None if verdict is None else not verdict,
        "words": float(out.words),
    }


def score(sample: ArticleSample, out: BaseModel) -> Scores:
    if isinstance(out, JudgeOutput):
        return _calibration(out)
    if isinstance(out, SutOutput):
        return _sut(out)
    raise TypeError(f"unexpected output {type(out).__name__}")
