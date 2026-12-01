"""Lesson `observability-langfuse`: traces, cost per trace, prompt versions, sampling."""

from __future__ import annotations

import json

from lab.domain.types import ChatRequest
from lab.lesson_api import FakeReply, LessonModule
from lab.lessons.observability_langfuse.dataset import LABEL_NAMES, SOURCE, IntentSample
from lab.lessons.observability_langfuse.enrich import ENRICHMENT
from lab.lessons.observability_langfuse.metrics import METRICS
from lab.lessons.observability_langfuse.narrative import CLAIMS, LESSON_ID, build_lesson
from lab.lessons.observability_langfuse.outputs import TriageOutput
from lab.lessons.observability_langfuse.prepare import prepare
from lab.lessons.observability_langfuse.scoring import score
from lab.lessons.observability_langfuse.variants import VARIANTS


def fake_responder(req: ChatRequest) -> FakeReply | str:
    """Offline previews: v1 intent JSON, v2 with reasoning, short draft reply."""
    text = " ".join(m.content or "" for m in req.messages)
    user = next((m.content or "" for m in reversed(req.messages) if m.role == "user"), "")
    if req.role == "drafter":
        return (
            "Thanks for reaching out. I've noted your request about the card delivery."
            " Please check the Cards section in the app, or contact support if it still"
            " hasn't arrived."
        )
    # Classifier: pick an intent that appears in the user text, else card_arrival.
    intent = "card_arrival"
    lowered = user.casefold()
    for name in LABEL_NAMES:
        key = name.rstrip("?").casefold().replace("_", " ")
        if key in lowered or name.rstrip("?").casefold() in lowered:
            intent = name
            break
    if "reasoning" in text.casefold() or "`reasoning`" in text:
        return json.dumps(
            {
                "reasoning": (
                    "The customer mentions waiting for a card that was ordered over a week ago,"
                    " which matches a delivery delay rather than activation or linking."
                ),
                "intent": intent,
            }
        )
    return json.dumps({"intent": intent})


LESSON: LessonModule[IntentSample, TriageOutput, object] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"classifier", "drafter"}),
    dataset=SOURCE,
    default_sample=200,
    sample_seed=20261130,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    prepare_version="1",
    enrichment=ENRICHMENT,
    fake_responder=fake_responder,
    notes=(
        "Lab pins prompt versions so variants can run interleaved; prose shows the label workflow.",
        "Prompt link via gateway metadata (existing_prompt_name / existing_prompt_version).",
        "Costs at OpenCode Go list prices.",
        "Sampling used the SDK TraceIdRatio rule applied by the lab (EXT-15).",
        "Span tree built with ctx.stage; root is <lesson>/<variant>, not triage.",
    ),
)
