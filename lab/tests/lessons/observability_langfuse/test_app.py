"""App pipeline offline: FakeGateway + FakeTraceReader enrichment."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from lab.adapters.langfuse_reader import FakeTraceReader
from lab.adapters.langfuse_tracer import NoopSpan
from lab.adapters.prompt_registry import InMemoryPromptRegistry
from lab.domain.config import AliasConfig, ModelsConfig
from lab.lesson_api import InlineDataset
from lab.lessons.observability_langfuse import LESSON, fake_responder
from lab.lessons.observability_langfuse.dataset import INFO
from lab.lessons.observability_langfuse.outputs import TriageOutput
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.lessons.observability_langfuse.fixtures import load_fixture_samples, load_trace

LESSON_MODELS = ModelsConfig(
    roles={
        "generator": "chat-small",
        "classifier": "chat-small",
        "drafter": "chat-small",
        "judge": "judge",
        "embedder": "embed",
        "reranker": "rerank",
    },
    aliases={
        "chat-small": AliasConfig(expected_upstream="deepseek-v4.1-flash", supports_seed=True),
        "judge": AliasConfig(expected_upstream="gpt-6-luna"),
        "embed": AliasConfig(expected_upstream="bge-m3", dimensions=1024),
        "rerank": AliasConfig(expected_upstream="BAAI/bge-reranker-base"),
    },
)


@pytest.fixture
def fixture_lesson():
    samples = load_fixture_samples()[:2]
    return dataclasses.replace(
        LESSON,
        dataset=InlineDataset(info=INFO, samples=tuple(samples)),
        default_sample=2,
        fake_responder=fake_responder,
    )


def _wired(tmp_path: Path, traces: FakeTraceReader | None = None):
    h = harness.make(tmp_path, responder=fake_responder, lesson_ids=(LESSON.id,))
    h.deps = dataclasses.replace(
        h.deps,
        models=LESSON_MODELS,
        prompts=InMemoryPromptRegistry(),
        traces=traces or FakeTraceReader(),
    )
    return h


@pytest.mark.asyncio
async def test_one_sample_per_variant_end_to_end(tmp_path: Path, fixture_lesson) -> None:
    h = _wired(tmp_path)

    summary = await run_lesson(fixture_lesson, RunOptions(sample=2), h.deps)
    assert summary.status == "complete"
    assert {v.variant_id for v in summary.variants} == {v.id for v in LESSON.variants}
    assert all(v.measured == 2 and v.crashes == 0 for v in summary.variants)

    by_variant: dict[str, list] = {}
    for key in h.store.run_keys(LESSON.id):
        loaded = h.store.load(key)
        assert loaded is not None
        manifest, records = loaded
        by_variant[manifest.config.variant_id] = records

    gateway = by_variant["v2_gateway_only"]
    assert all(not r.traced for r in gateway)
    assert all(r.trace_id is None for r in gateway)

    traced = by_variant["v2_traced"]
    assert all(r.traced for r in traced)
    assert all(r.trace_id for r in traced)
    assert all(set(r.stages) >= {"classify", "validate", "draft"} for r in traced)

    out = TriageOutput.model_validate(traced[0].output)
    assert out.intent is not None
    assert out.reply is not None


@pytest.mark.asyncio
async def test_enrichment_with_fake_trace_reader(tmp_path: Path, fixture_lesson) -> None:
    complete = load_trace("trace_complete.json")
    linked = load_trace("trace_prompt_linked.json")

    class SeedingReader(FakeTraceReader):
        async def observations(self, trace_id: str) -> list:
            self.calls.append(trace_id)
            if len(self.calls) % 3 == 0:
                return linked
            return complete

    h = _wired(tmp_path, traces=SeedingReader())
    summary = await run_lesson(fixture_lesson, RunOptions(sample=2), h.deps)
    assert summary.status == "complete"

    # Enrichment written for traced variants.
    for key in h.store.run_keys(LESSON.id):
        loaded = h.store.load(key)
        assert loaded is not None
        manifest, _ = loaded
        if manifest.config.variant_id == "v2_gateway_only":
            continue
        enrich = h.store.load_enrichment(key, "1")
        assert enrich is not None
        assert enrich


def test_unsampled_traceparent_flags_00() -> None:
    span = NoopSpan("aabbccddeeff00112233445566778899", sampled=False)
    parent = span.traceparent()
    assert parent is not None and parent.endswith("-00")


def test_tracing_off_has_no_traceparent() -> None:
    span = NoopSpan(None)
    assert span.traceparent() is None
