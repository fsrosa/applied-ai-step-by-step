"""`demo-lesson`: the reference lesson module for the extension API (see `lab/README.md`).

Weather questions answered with a `get_weather(city, unit)` call: first as JSON asked for in
the prompt, then with native tool calling. Inline dataset, no downloads. It is an example,
not a published lesson: it is not in `lessons/catalog.json`, so it can only be exported into a
lessons directory whose catalog lists it (the CLI end-to-end test uses a temp directory).
"""

from __future__ import annotations

import json
import re

from lesson_contract import Lesson, Scene
from lesson_contract.authoring import entity, flow, link, scene, step
from pydantic import BaseModel

from lab import authoring as la
from lab.domain import aggregate as agg
from lab.domain import metric_defs
from lab.lesson_api import (
    ChatRequest,
    Claim,
    DatasetInfo,
    FakeReply,
    FnVariant,
    InlineDataset,
    LessonModule,
    LessonResults,
    Message,
    MetricSpec,
    RunContext,
    Scores,
    ToolCall,
    ToolSpec,
)

LESSON_ID = "demo-lesson"
TITLE = "Demo lesson"

CITIES = ("Lisbon", "Recife", "Oslo", "Nairobi", "Lima", "Osaka", "Porto", "Quito")


class WeatherQuestion(BaseModel, frozen=True):
    id: str
    stratum: str  # the unit the user asks for
    city: str

    @property
    def text(self) -> str:
        return f"How warm is it in {self.city} right now, in {self.stratum}?"


class WeatherCall(BaseModel):
    raw: str
    city: str | None
    unit: str | None


SAMPLES = tuple(
    WeatherQuestion(id=f"w{i:02d}", stratum=unit, city=city)
    for i, (city, unit) in enumerate((c, u) for u in ("celsius", "fahrenheit") for c in CITIES)
)

DATASET = InlineDataset(
    info=DatasetInfo(
        name="Demo weather questions",
        url="https://github.com/applied-ai-step-by-step/applied-ai-step-by-step",
        license="MIT",
        revision="demo-1",
        subset="16 generated questions",
        redistributable=True,
    ),
    samples=SAMPLES,
)

WEATHER_TOOL = ToolSpec(
    name="get_weather",
    description="Current temperature for a city.",
    parameters={
        "type": "object",
        "properties": {
            "city": {"type": "string"},
            "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]},
        },
        "required": ["city", "unit"],
        "additionalProperties": False,
    },
)


def parse_call(arguments: str | None) -> tuple[str | None, str | None]:
    try:
        data = json.loads(arguments or "")
    except ValueError:
        return None, None
    if not isinstance(data, dict):
        return None, None
    city, unit = data.get("city"), data.get("unit")
    return (city if isinstance(city, str) else None, unit if isinstance(unit, str) else None)


async def prompt_json(q: WeatherQuestion, ctx: RunContext, _: None) -> WeatherCall:
    instruction = (
        'Reply only with JSON for a get_weather call: {"city": <string>, '
        '"unit": "celsius" | "fahrenheit"}.'
    )
    result = await ctx.chat(
        "generator",
        [Message(role="system", content=instruction), Message(role="user", content=q.text)],
    )
    city, unit = parse_call(result.content)
    return WeatherCall(raw=result.content or "", city=city, unit=unit)


async def tool_call(q: WeatherQuestion, ctx: RunContext, _: None) -> WeatherCall:
    result = await ctx.chat(
        "generator",
        [Message(role="user", content=q.text)],
        tools=[WEATHER_TOOL],
        tool_choice="required",
    )
    call = result.tool_calls[0] if result.tool_calls else None
    if call is not None:
        ctx.tools.record(call.name)
    city, unit = parse_call(call.arguments if call else None)
    return WeatherCall(raw=call.arguments if call else (result.content or ""), city=city, unit=unit)


VARIANTS = [
    FnVariant(id="prompt_json", version="1", output_type=WeatherCall, fn=prompt_json),
    FnVariant(id="tool_call", version="1", output_type=WeatherCall, fn=tool_call),
]


def score(q: WeatherQuestion, out: WeatherCall) -> Scores:
    parsed = out.city is not None and out.unit is not None
    return {"parsed": parsed, "correct": parsed and out.city == q.city and out.unit == q.stratum}


METRICS = [
    MetricSpec(metric_defs.parse_failure_rate(), agg.rate("parsed", equals=False)),
    MetricSpec(metric_defs.success_rate(), agg.rate("correct")),
    MetricSpec(metric_defs.latency_p50(), agg.latency_p(50)),
    MetricSpec(metric_defs.tokens_per_request(), agg.tokens_per_request()),
    MetricSpec(metric_defs.cost_per_1k(), agg.cost_per_1k()),
]


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline preview: prompt-only JSON drifts (prose or wrong keys) on some questions."""
    if req.role != "generator":
        return "OK"
    text = req.messages[-1].content or ""
    match = re.search(r"in (\w+) right now, in (\w+)", text)
    city, unit = match.groups() if match else ("?", "celsius")
    args = json.dumps({"city": city, "unit": unit})
    if req.tools:
        return FakeReply(tool_calls=(ToolCall(id="call_1", name="get_weather", arguments=args),))
    drift = sum(map(ord, city)) % 4
    if drift == 0:
        return f"It is probably mild in {city}; let me check."
    if drift == 1:
        return json.dumps({"location": city, "unit": unit})
    return args


def _scene(active: str) -> Scene:
    return scene(
        entities=[
            entity("app", "service", "App", 0, 0, status="active" if active == "app" else "idle"),
            entity("llm", "llm", "LLM", 2, 0, status="active" if active == "llm" else "idle"),
            entity(
                "tool", "tool", "get_weather", 4, 0, status="active" if active == "tool" else "idle"
            ),
        ],
        links=[link("app", "llm", arrow="both"), link("app", "tool", arrow="both")],
        flows=[
            flow("ask", "app", "llm"),
            flow("call", "llm", "app", kind="response", order=1),
            flow("run", "app", "tool", order=2),
        ],
    )


def build_lesson(results: LessonResults) -> Lesson:
    before = la.fmt_metric(results, "prompt_json", "parse_failure_rate")
    after = la.fmt_metric(results, "tool_call", "parse_failure_rate")
    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": "A two-step example lesson that exercises the lab framework end to end.",
            "level": "beginner",
            "minutes": 3,
            "layout": {"cols": 5, "rows": 1},
            "metrics": results.metrics,
            "goals": [{"text": "Compare prompt-only JSON with tool calling", "step": "tool-call"}],
            "steps": [
                step(
                    "prompt-json",
                    short="Prompt JSON",
                    chapter="problem",
                    title="Asking for a JSON call",
                    body=f"The prompt asks for the call as JSON. Parse failures: {before}.",
                    scene=_scene("llm"),
                    in_production="Any parse failure is a request the application cannot serve.",
                    **la.step_fields(results, "prompt_json"),
                ),
                step(
                    "tool-call",
                    short="Tool calling",
                    chapter="technique",
                    title="Native tool calling",
                    body=f"With the tool declared, parse failures go from {before} to {after}.",
                    scene=_scene("tool"),
                    **la.step_fields(results, "tool_call"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap",
                    body="Declare the call as a tool instead of describing it in the prompt.",
                    scene=_scene("app"),
                    metrics=la.unmeasured(results),
                ),
            ],
            "provenance": results.provenance,
        }
    )


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


CLAIMS = [
    Claim(
        "Tool calling parses at least as often as prompt-only JSON",
        lambda r: (
            _rate(r, "tool_call", "parse_failure_rate")
            <= _rate(r, "prompt_json", "parse_failure_rate")
        ),
    )
]

LESSON: LessonModule[WeatherQuestion, WeatherCall, None] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator"}),
    dataset=DATASET,
    default_sample=12,
    sample_seed=7,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    fake_responder=fake_responder,
)
