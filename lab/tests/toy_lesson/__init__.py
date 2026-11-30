"""Minimal 3-step lesson used by the framework tests: arithmetic questions answered as JSON,
first with "reply with JSON" in the prompt, then with JSON mode."""

from __future__ import annotations

import json
import re

from lesson_contract import Lesson
from lesson_contract.authoring import entity, flow, link, scene, step
from pydantic import BaseModel

from lab import authoring as la
from lab.adapters.fake_gateway import FakeReply
from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.domain.types import ChatRequest, Message
from lab.lesson_api import (
    Claim,
    DatasetInfo,
    FnVariant,
    InlineDataset,
    LessonModule,
    LessonResults,
    MetricSpec,
    RunContext,
    Scores,
)

LESSON_ID = "toy-lesson"


class Question(BaseModel, frozen=True):
    id: str
    stratum: str
    a: int
    b: int

    @property
    def expected(self) -> int:
        return self.a * self.b


class Answer(BaseModel):
    raw: str
    value: int | None


SAMPLES = tuple(
    Question(id=f"q{i:03d}", stratum="small" if i % 2 else "large", a=i % 9 + 2, b=i % 7 + 3)
    for i in range(40)
)

DATASET = InlineDataset(
    info=DatasetInfo(
        name="Toy arithmetic",
        url="https://example.com/toy-arithmetic",
        license="MIT",
        revision="toy-1",
        subset="products of small integers",
        redistributable=True,
    ),
    samples=SAMPLES,
)


def _messages(q: Question, instruction: str) -> list[Message]:
    return [
        Message(role="system", content=instruction),
        Message(role="user", content=f"What is {q.a} * {q.b}?"),
    ]


def parse_answer(text: str | None) -> int | None:
    try:
        data = json.loads(text or "")
    except ValueError:
        return None
    value = data.get("answer") if isinstance(data, dict) else None
    return value if isinstance(value, int) else None


async def prompt_only(q: Question, ctx: RunContext, _: None) -> Answer:
    result = await ctx.chat("generator", _messages(q, 'Reply only with JSON: {"answer": <int>}.'))
    return Answer(raw=result.content or "", value=parse_answer(result.content))


async def json_mode(q: Question, ctx: RunContext, _: None) -> Answer:
    result = await ctx.chat(
        "generator",
        _messages(q, 'Reply with JSON: {"answer": <int>}.'),
        response_format={"type": "json_object"},
    )
    return Answer(raw=result.content or "", value=parse_answer(result.content))


VARIANTS = [
    FnVariant(id="prompt_only", version="1", output_type=Answer, fn=prompt_only),
    FnVariant(id="json_mode", version="1", output_type=Answer, fn=json_mode),
]


def score(q: Question, out: Answer) -> Scores:
    return {"parsed": out.value is not None, "correct": out.value == q.expected}


METRICS = [
    MetricSpec(metric_defs.parse_failure_rate(), agg.rate("parsed", equals=False)),
    MetricSpec(metric_defs.success_rate(), agg.rate("correct")),
    MetricSpec(metric_defs.latency_p50(), agg.latency_p(50)),
    MetricSpec(metric_defs.tokens_per_request(), agg.tokens_per_request()),
    MetricSpec(metric_defs.cost_per_1k(), agg.cost_per_1k()),
]


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Prompt-only answers drift into prose for some questions; JSON mode never does."""
    if req.role != "generator":
        return "OK"
    question = req.messages[-1].content or ""
    a, b = (int(x) for x in re.findall(r"\d+", question)[:2])
    if req.response_format is None and (a + b) % 4 == 0:
        return f"Sure! The answer is {a * b}."
    return json.dumps({"answer": a * b})


def _scene(highlight: str) -> object:
    return scene(
        entities=[
            entity("app", "service", "App", 0, 0),
            entity("llm", "llm", "LLM", 2, 0, status="active" if highlight == "llm" else "idle"),
        ],
        links=[link("app", "llm", arrow="both")],
        flows=[flow("ask", "app", "llm"), flow("answer", "llm", "app", kind="response", order=1)],
    )


def build_lesson(results: LessonResults) -> Lesson:
    before = la.fmt_metric(results, "prompt_only", "parse_failure_rate")
    after = la.fmt_metric(results, "json_mode", "parse_failure_rate")
    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": "Toy lesson",
            "summary": "A tiny lesson used by the lab's own tests.",
            "level": "beginner",
            "minutes": 3,
            "layout": {"cols": 3, "rows": 1},
            "metrics": results.metrics,
            "goals": [{"text": "See parse failures drop", "step": "json-mode"}],
            "steps": [
                step(
                    "prompt-only",
                    short="Prompt only",
                    chapter="problem",
                    title="Asking nicely for JSON",
                    body=f"Parse failures: {before}.",
                    scene=_scene("app"),  # type: ignore[arg-type]
                    in_production="Generic production note.",
                    **la.step_fields(results, "prompt_only"),
                ),
                step(
                    "json-mode",
                    short="JSON mode",
                    chapter="technique",
                    title="JSON mode",
                    body=f"Parse failures drop from {before} to {after}.",
                    scene=_scene("llm"),  # type: ignore[arg-type]
                    **la.step_fields(results, "json_mode"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap",
                    body="Constrain the output format at the provider.",
                    scene=_scene("app"),  # type: ignore[arg-type]
                    metrics=la.unmeasured(results),
                ),
            ],
            "provenance": results.provenance,
        }
    )


def _pfr(results: LessonResults, variant: str) -> float:
    value = results.variants[variant].metrics["parse_failure_rate"]
    assert value is not None
    return value


CLAIMS = [
    Claim(
        "JSON mode lowers parse failures vs prompt-only",
        lambda r: _pfr(r, "json_mode") < _pfr(r, "prompt_only"),
    )
]

LESSON: LessonModule[Question, Answer, None] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator"}),
    dataset=DATASET,
    default_sample=20,
    sample_seed=42,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    fake_responder=fake_responder,
)
