"""Per-sample scores from TriageOutput. Pure."""

from __future__ import annotations

from lab.lesson_api import Scores
from lab.lessons.observability_langfuse.dataset import IntentSample
from lab.lessons.observability_langfuse.outputs import TriageOutput


def score(sample: IntentSample, output: TriageOutput) -> Scores:
    return {
        "intent_correct": bool(output.intent_correct),
        "parsed": output.intent is not None,
        "sampled": output.sampled,
    }
