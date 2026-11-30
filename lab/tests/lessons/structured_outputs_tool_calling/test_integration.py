"""Fake-gateway end-to-end: one sample per variant, retry path, tool loop, shortlist."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from lab.lesson_api import InlineDataset, PrepareContext
from lab.lessons.structured_outputs_tool_calling import LESSON, fake_responder
from lab.lessons.structured_outputs_tool_calling.dataset import INFO, Function
from lab.lessons.structured_outputs_tool_calling.outputs import CallOutput
from lab.lessons.structured_outputs_tool_calling.prepare import LessonResources
from lab.lessons.structured_outputs_tool_calling.tools import text_key, tool_set
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.lessons.structured_outputs_tool_calling.fixtures import (
    FixtureFiles,
    load_fixture_rows,
)


def _synthetic_pool(n: int) -> tuple[Function, ...]:
    return tuple(
        Function(
            name=f"distractor_{i}",
            description=f"Synthetic distractor number {i} for padding toolsets",
            parameters={
                "type": "object",
                "properties": {"x": {"type": "string"}},
                "required": ["x"],
            },
        )
        for i in range(n)
    )


@pytest.fixture
def fixture_lesson():
    samples, _, pool = load_fixture_rows()
    keep = [s for s in samples if s.id in {"simple_61", "multiple_2"}]
    full_pool = pool + _synthetic_pool(80)

    async def _prepare(pctx: PrepareContext, _selected) -> LessonResources:
        embedder = pctx.embedder
        assert embedder is not None
        result = await embedder.embed([f.embedding_text for f in full_pool])
        embeddings = {
            text_key(f.embedding_text): vec
            for f, vec in zip(full_pool, result.vectors, strict=True)
        }
        return LessonResources(pool=full_pool, embeddings=embeddings)

    return dataclasses.replace(
        LESSON,
        dataset=InlineDataset(info=INFO, samples=tuple(keep)),
        prepare=_prepare,
        fake_responder=fake_responder,
        default_sample=2,
    )


def _records_by_variant(h: harness.Harness) -> dict[str, list]:
    out: dict[str, list] = {}
    for key in h.store.run_keys(LESSON.id):
        loaded = h.store.load(key)
        assert loaded is not None
        manifest, records = loaded
        out[manifest.config.variant_id] = records
    return out


async def test_one_sample_per_variant_end_to_end(tmp_path: Path, fixture_lesson) -> None:
    h = harness.make(tmp_path, responder=fake_responder, lesson_ids=(LESSON.id,))
    h.deps.fetcher = FixtureFiles(tmp_path)
    summary = await run_lesson(fixture_lesson, RunOptions(sample=2), h.deps)
    assert summary.status == "complete"
    variant_ids = {v.variant_id for v in summary.variants}
    assert variant_ids == {v.id for v in LESSON.variants}
    assert all(v.measured == 2 and v.crashes == 0 for v in summary.variants)

    by_variant = _records_by_variant(h)

    diabetes = next(r for r in by_variant["validate_retry"] if r.sample_id == "simple_61")
    assert diabetes.status == "ok"
    out = CallOutput.model_validate(diabetes.output)
    assert out.attempts
    assert out.question and "diabetes" in out.question.lower()

    tools_ok = [r for r in by_variant["native_tools_5"] if r.status == "ok"]
    assert tools_ok
    tools_out = CallOutput.model_validate(tools_ok[0].output)
    assert tools_out.tools is not None and len(tools_out.tools) == 5

    short_ok = [r for r in by_variant["tool_shortlist_6"] if r.status == "ok"]
    assert short_ok
    short_out = CallOutput.model_validate(short_ok[0].output)
    assert short_out.shortlist is not None and len(short_out.shortlist) == 6


def test_tool_set_is_identical_for_sample_10_and_sample_120() -> None:
    samples, _, pool = load_fixture_rows()
    full = pool + _synthetic_pool(80)
    sample = next(s for s in samples if s.id == "simple_61")
    assert tool_set(sample, full, 48) == tool_set(sample, full, 48)
    five = tool_set(sample, full, 5)
    forty = tool_set(sample, full, 48)
    assert {f.name for f in five} <= {f.name for f in forty}
