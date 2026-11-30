"""Two-step triage pipeline: classify → validate → draft. Spans via `ctx.stage` (EXT-11)."""

from __future__ import annotations

from lab.adapters.prompt_registry import PromptRef
from lab.lesson_api import Message, RunContext
from lab.lessons.observability_langfuse.dataset import IntentSample
from lab.lessons.observability_langfuse.outputs import TriageOutput
from lab.lessons.observability_langfuse.parsing import parse_intent
from lab.lessons.observability_langfuse.prompts import (
    ClassifierVersion,
    classifier_text,
    compile_drafter,
)

JSON_OBJECT = {"type": "json_object"}
MAX_TOKENS_CLASSIFY = 256
MAX_TOKENS_DRAFT = 128


async def triage(
    sample: IntentSample,
    ctx: RunContext,
    *,
    classifier_version: ClassifierVersion,
    classifier_prompt: PromptRef | None = None,
    drafter_prompt: PromptRef | None = None,
) -> TriageOutput:
    """Run classify / validate / draft. Stage spans honour the variant's TracingPolicy."""
    system = classifier_text(classifier_version)
    intent: str | None = None
    reasoning: str | None = None
    error: str | None = None
    classifier_raw: str | None = None
    reply: str | None = None

    async with ctx.stage("classify") as classify_span:
        result = await ctx.chat(
            "classifier",
            [
                Message(role="system", content=system),
                Message(role="user", content=sample.text),
            ],
            response_format=JSON_OBJECT,
            max_tokens=MAX_TOKENS_CLASSIFY,
            temperature=0.0,
            prompt=classifier_prompt,
        )
        classifier_raw = result.content or ""
        intent, reasoning, error = parse_intent(classifier_raw)
        classify_span.update(output={"intent": intent, "error": error})

    async with ctx.stage("validate") as validate_span:
        correct = intent is not None and intent == sample.label
        if intent is None:
            correct = False
        validate_span.update(output={"intent_correct": correct})
        validate_span.score("intent_correct", correct)

    if intent is not None:
        async with ctx.stage("draft") as draft_span:
            draft_system = compile_drafter(intent)
            draft = await ctx.chat(
                "drafter",
                [
                    Message(role="system", content=draft_system),
                    Message(role="user", content=sample.text),
                ],
                max_tokens=MAX_TOKENS_DRAFT,
                temperature=0.0,
                prompt=drafter_prompt,
            )
            reply = draft.content
            draft_span.update(output={"reply": reply})
    else:
        # Still open an empty draft stage so the span tree shape matches traced variants.
        async with ctx.stage("draft") as draft_span:
            draft_span.update(output={"reply": None, "skipped": True})

    correct = bool(intent is not None and intent == sample.label)
    parent = ctx.span.traceparent()
    return TriageOutput(
        intent=intent,
        intent_correct=correct,
        reply=reply,
        trace_id=ctx.span.trace_id,
        sampled=bool(parent and parent.endswith("-01")),
        error=error,
        reasoning=reasoning,
        classifier_raw=classifier_raw,
    )
