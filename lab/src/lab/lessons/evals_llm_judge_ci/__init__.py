"""Lesson `evals-llm-judge-ci`: labeled dataset -> calibrated LLM judge -> regression gate in CI."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel

from lab.lesson_api import ChatRequest, FakeReply, LessonModule
from lab.lessons.evals_llm_judge_ci.dataset import SOURCE, ArticleSample
from lab.lessons.evals_llm_judge_ci.metrics import METRICS
from lab.lessons.evals_llm_judge_ci.narrative import (
    CLAIMS,
    LESSON_ID,
    NOTES,
    build_lesson,
)
from lab.lessons.evals_llm_judge_ci.scoring import score
from lab.lessons.evals_llm_judge_ci.variants import VARIANTS

_UNFAITHFUL_HINT = re.compile(
    r"sterling says he is the former|background|newsletter|why it matters|outside the article",
    re.I,
)


def _schema_name(req: ChatRequest) -> str | None:
    fmt = req.response_format
    if not isinstance(fmt, dict) or fmt.get("type") != "json_schema":
        return None
    schema = fmt.get("json_schema")
    if not isinstance(schema, dict):
        return None
    name = schema.get("name")
    return name if isinstance(name, str) else None


def _looks_unfaithful(text: str) -> bool:
    return bool(_UNFAITHFUL_HINT.search(text))


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Plausible generator summaries and structured judge replies for `--fake` previews."""
    text = " ".join(m.content or "" for m in req.messages)
    name = _schema_name(req)
    if req.role == "judge":
        if name == "verdict":
            return json.dumps({"faithful": not _looks_unfaithful(text)})
        if name == "truths":
            return json.dumps({"truths": ["The article states the main reported facts."]})
        if name == "claims":
            return json.dumps({"claims": ["The summary restates a reported fact."]})
        if name == "verdicts":
            # Contradiction-only: pass additions that don't contradict (the lesson's gap).
            verdict = "yes"
            return json.dumps({"verdicts": [{"verdict": verdict, "reason": "no contradiction"}]})
        if name in {"reasonscore", "reason_score"}:
            score = 3.0 if _looks_unfaithful(text) else 9.0
            reason = "unsupported addition" if score < 8 else "supported"
            return json.dumps({"reason": reason, "score": score})
        return json.dumps({"faithful": True})
    # Generator: prompt v2 asks for engaging background.
    if "engaging" in text.lower() or "newsletter" in text.lower():
        return (
            "In a development that shook the league, the story adds brief background on why it"
            " matters for sports governance. The article's named people exchanged gifts worth"
            " millions, and the newsletter framing flags wider cultural stakes."
        )
    lead = next((m.content or "" for m in req.messages if m.role == "user"), "")
    sentence = " ".join(lead.split())[:180]
    if sentence.startswith("(CNN)"):
        sentence = sentence[len("(CNN)") :].lstrip()
    end = sentence.find(". ")
    return (sentence if end < 0 else sentence[: end + 1]) or "The article reports the main facts."


LESSON: LessonModule[ArticleSample, BaseModel, None] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"judge", "generator"}),
    dataset=SOURCE,
    default_sample=83,
    sample_seed=20261130,
    stratify=False,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    notes=NOTES,
    fake_responder=fake_responder,
)
