"""Idempotent Langfuse prompt registration (EXT-17)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from lab.adapters.prompt_registry import PromptRef
from lab.lesson_api import PrepareContext
from lab.lessons.observability_langfuse.dataset import IntentSample
from lab.lessons.observability_langfuse.prompts import (
    CLASSIFIER_NAME,
    CLASSIFIER_V1,
    CLASSIFIER_V2,
    DRAFTER_NAME,
    DRAFTER_V1,
)

_CACHE = "prompt_refs.json"


@dataclass(frozen=True)
class LessonResources:
    classifier_v1: PromptRef
    classifier_v2: PromptRef
    drafter_v1: PromptRef


def _load(path) -> LessonResources | None:
    if not path.is_file():
        return None
    data = json.loads(path.read_text())
    return LessonResources(
        classifier_v1=PromptRef.model_validate(data["classifier_v1"]),
        classifier_v2=PromptRef.model_validate(data["classifier_v2"]),
        drafter_v1=PromptRef.model_validate(data["drafter_v1"]),
    )


def _save(path, resources: LessonResources) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "classifier_v1": resources.classifier_v1.model_dump(),
                "classifier_v2": resources.classifier_v2.model_dump(),
                "drafter_v1": resources.drafter_v1.model_dump(),
            }
        )
    )


async def prepare(pctx: PrepareContext, _samples: Sequence[IntentSample]) -> LessonResources:
    if pctx.prompts is None:
        raise RuntimeError("lesson observability-langfuse requires a PromptRegistry")
    cached = _load(pctx.artifacts.path(_CACHE))
    if cached is not None:
        return cached
    # Create each text once. Do not re-ensure an older text after a newer one: ensure only
    # compares against the latest version (EXT-17), so that would mint a duplicate.
    v1 = await pctx.prompts.ensure(CLASSIFIER_NAME, CLASSIFIER_V1, labels=["stable"])
    v2 = await pctx.prompts.ensure(CLASSIFIER_NAME, CLASSIFIER_V2, labels=["production"])
    drafter = await pctx.prompts.ensure(DRAFTER_NAME, DRAFTER_V1, labels=["production"])
    resources = LessonResources(classifier_v1=v1, classifier_v2=v2, drafter_v1=drafter)
    _save(pctx.artifacts.path(_CACHE), resources)
    return resources
