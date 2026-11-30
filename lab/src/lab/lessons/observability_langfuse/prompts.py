"""Classifier and drafter prompt texts, hashes and compilation (spec §3-4). Pure."""

from __future__ import annotations

import hashlib
from typing import Literal

from lab.lessons.observability_langfuse.dataset import LABEL_NAMES

ClassifierVersion = Literal[1, 2]

CLASSIFIER_NAME = "banking77-intent-classifier"
DRAFTER_NAME = "banking77-reply-drafter"

_INTENTS_BLOCK = "\n".join(f"- {name}" for name in LABEL_NAMES)

CLASSIFIER_V1 = (
    "You are a banking support intent classifier. Choose exactly one intent from the list"
    ' below and reply with a JSON object {"intent": "<name>"}.\n\n'
    f"Intents:\n{_INTENTS_BLOCK}"
)

CLASSIFIER_V2 = (
    "You are a banking support intent classifier. Choose exactly one intent from the list"
    " below. Before answering, explain your reasoning in two or three sentences in a"
    " `reasoning` field, then reply with a JSON object"
    ' {"reasoning": "...", "intent": "<name>"}.\n\n'
    f"Intents:\n{_INTENTS_BLOCK}"
)

DRAFTER_V1 = (
    "Reply to the customer in at most 60 words. Detected intent: {{intent}}. Do not invent"
    " account details, amounts or policies; if action is needed, point to the in-app section"
    " or the support team."
)


def content_sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


CLASSIFIER_SHA = {
    1: content_sha(CLASSIFIER_V1),
    2: content_sha(CLASSIFIER_V2),
}
DRAFTER_SHA = content_sha(DRAFTER_V1)


def classifier_text(version: ClassifierVersion) -> str:
    return CLASSIFIER_V1 if version == 1 else CLASSIFIER_V2


def compile_drafter(intent: str) -> str:
    return DRAFTER_V1.replace("{{intent}}", intent)
