"""EXT-9 prepare spend in the estimate; EXT-10 cached-prompt tokens in estimates."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest

from lab.domain.budget import PlannedCalls, estimate_run
from lab.domain.cost import call_cost
from lab.domain.types import Usage
from lab.lesson_api import CallEstimate, FnVariant
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.builders import PRICING
from tests.toy_lesson import LESSON, Answer, Question, prompt_only
from tests.toy_lesson import VARIANTS as TOY_VARIANTS


def test_cached_prompt_tokens_are_priced_at_the_cached_rate() -> None:
    plain = estimate_run([PlannedCalls("v", "deepseek-v4.1-flash", 10, 3000, 100)], PRICING, 1.0)
    cached = estimate_run(
        [PlannedCalls("v", "deepseek-v4.1-flash", 10, 3000, 100, 2400)], PRICING, 1.0
    )
    price = PRICING.models["deepseek-v4.1-flash"]
    expected = call_cost(
        Usage(prompt_tokens=30_000, completion_tokens=1000, cached_prompt_tokens=24_000), price
    )
    assert cached.total_usd == pytest.approx(expected)
    assert cached.total_usd < plain.total_usd
    assert cached.total_tokens == plain.total_tokens


def test_cached_prompt_tokens_cannot_exceed_prompt_tokens() -> None:
    with pytest.raises(ValueError, match="cached_prompt_tokens"):
        CallEstimate(prompt_tokens=100, completion_tokens=10, cached_prompt_tokens=101)


def _caching_variant(share: float) -> FnVariant[Question, Answer, None]:
    def estimate(q: Question) -> list[CallEstimate]:
        return [
            CallEstimate(
                prompt_tokens=3000, completion_tokens=50, cached_prompt_tokens=int(3000 * share)
            )
        ] * 4

    base = TOY_VARIANTS[0]
    return dataclasses.replace(base, estimate_fn=estimate)


async def test_estimate_warns_when_assumed_cache_share_exceeds_the_measured_one(
    tmp_path: Path,
) -> None:
    h = harness.make(tmp_path)
    lesson = dataclasses.replace(LESSON, variants=[_caching_variant(0.8)])
    unmeasured = await run_lesson(lesson, RunOptions(sample=3, dry_run=True), h.deps)
    assert any("80% cached prompt tokens, not measured yet" in w for w in unmeasured.warnings)

    await run_lesson(lesson, RunOptions(sample=3), h.deps)  # the fake gateway caches nothing
    grown = await run_lesson(lesson, RunOptions(sample=6, dry_run=True), h.deps)
    assert any("assumes 80%" in w and "measured 0%" in w for w in grown.warnings)

    honest = dataclasses.replace(LESSON, variants=[_caching_variant(0.0)])
    quiet = await run_lesson(honest, RunOptions(sample=6, dry_run=True), h.deps)
    assert not any("cached prompt tokens" in w for w in quiet.warnings)


async def test_prepare_estimate_appears_as_its_own_line(tmp_path: Path) -> None:
    h = harness.make(tmp_path)

    def corpus() -> list[CallEstimate]:
        return [CallEstimate(prompt_tokens=50_000, completion_tokens=0, role="embedder")]

    lesson = dataclasses.replace(
        LESSON,
        roles=LESSON.roles | {"embedder"},
        variants=[
            FnVariant(id="v", version="1", output_type=TOY_VARIANTS[0].output_type, fn=prompt_only)
        ],
        prepare_estimate=corpus,
    )
    summary = await run_lesson(lesson, RunOptions(sample=2, dry_run=True), h.deps)
    assert summary.estimate is not None
    lines = {line.label: line for line in summary.estimate.lines}
    assert lines["prepare"].prompt_tokens == 50_000 * h.deps.lab.safety_factor
    assert lines["prepare"].samples == 1
    assert {"v", "warmup", "prepare"} <= set(lines)
