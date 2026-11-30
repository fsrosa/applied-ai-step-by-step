"""Five measured variants (spec §4)."""

from __future__ import annotations

from collections.abc import Sequence

from lab.domain.tracing import TracingPolicy
from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.observability_langfuse.app import triage
from lab.lessons.observability_langfuse.dataset import IntentSample
from lab.lessons.observability_langfuse.outputs import TriageOutput
from lab.lessons.observability_langfuse.prepare import LessonResources
from lab.lessons.observability_langfuse.prompts import (
    CLASSIFIER_SHA,
    DRAFTER_SHA,
    ClassifierVersion,
)

VERSION = "1"

# Spec §7 token estimates.
_CLASSIFY_IN = 815
_DRAFT_IN = 145
_DRAFT_OUT = 75
_V2_OUT = 90
_V1_OUT = 12


def _estimate_v2(_sample: IntentSample) -> Sequence[CallEstimate]:
    return (
        CallEstimate(_CLASSIFY_IN, _V2_OUT, role="classifier", cached_prompt_tokens=700),
        CallEstimate(_DRAFT_IN, _DRAFT_OUT, role="drafter"),
    )


def _estimate_v1(_sample: IntentSample) -> Sequence[CallEstimate]:
    return (
        CallEstimate(_CLASSIFY_IN, _V1_OUT, role="classifier", cached_prompt_tokens=700),
        CallEstimate(_DRAFT_IN, _DRAFT_OUT, role="drafter"),
    )


def _params(classifier_version: ClassifierVersion, *, managed: bool) -> dict:
    return {
        "classifier_version": classifier_version,
        "classifier_sha": CLASSIFIER_SHA[classifier_version],
        "drafter_sha": DRAFTER_SHA,
        "prompt_source": "langfuse" if managed else "code",
    }


async def _run_v2_code(
    sample: IntentSample, ctx: RunContext, _resources: LessonResources
) -> TriageOutput:
    return await triage(sample, ctx, classifier_version=2)


async def _run_v2_managed(
    sample: IntentSample, ctx: RunContext, resources: LessonResources
) -> TriageOutput:
    return await triage(
        sample,
        ctx,
        classifier_version=2,
        classifier_prompt=resources.classifier_v2,
        drafter_prompt=resources.drafter_v1,
    )


async def _run_v1_managed(
    sample: IntentSample, ctx: RunContext, resources: LessonResources
) -> TriageOutput:
    return await triage(
        sample,
        ctx,
        classifier_version=1,
        classifier_prompt=resources.classifier_v1,
        drafter_prompt=resources.drafter_v1,
    )


VARIANTS = [
    FnVariant(
        id="v2_gateway_only",
        version=VERSION,
        output_type=TriageOutput,
        fn=_run_v2_code,
        params=_params(2, managed=False),
        expected_calls=2.0,
        estimate_fn=_estimate_v2,
        tracing=TracingPolicy(mode="off"),
    ),
    FnVariant(
        id="v2_traced",
        version=VERSION,
        output_type=TriageOutput,
        fn=_run_v2_code,
        params=_params(2, managed=False),
        expected_calls=2.0,
        estimate_fn=_estimate_v2,
        tracing=TracingPolicy(mode="on"),
    ),
    FnVariant(
        id="v2_managed",
        version=VERSION,
        output_type=TriageOutput,
        fn=_run_v2_managed,
        params=_params(2, managed=True),
        expected_calls=2.0,
        estimate_fn=_estimate_v2,
        tracing=TracingPolicy(mode="on"),
    ),
    FnVariant(
        id="v1_managed",
        version=VERSION,
        output_type=TriageOutput,
        fn=_run_v1_managed,
        params=_params(1, managed=True),
        expected_calls=2.0,
        estimate_fn=_estimate_v1,
        tracing=TracingPolicy(mode="on"),
    ),
    FnVariant(
        id="v1_sampled_25",
        version=VERSION,
        output_type=TriageOutput,
        fn=_run_v1_managed,
        params={**_params(1, managed=True), "sample_rate": 0.25},
        expected_calls=2.0,
        estimate_fn=_estimate_v1,
        tracing=TracingPolicy(mode="on", sample_rate=0.25),
    ),
]
