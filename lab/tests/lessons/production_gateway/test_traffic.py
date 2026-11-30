"""Pure traffic stream builders."""

from __future__ import annotations

from lab.lessons.production_gateway.traffic import (
    build_stream,
    distinct_prompt_count,
    expected_repeat_share,
    filter_benign_prompts,
)
from tests.lessons.production_gateway.fixtures import deepset_train


def test_stream_repeats_follow_the_seeded_zipf_draw() -> None:
    prompts = filter_benign_prompts(deepset_train())
    assert len(prompts) >= 30
    a = build_stream(prompts, n_requests=60, n_unique=30, seed=808)
    b = build_stream(prompts, n_requests=60, n_unique=30, seed=808)
    assert [s.prompt_id for s in a] == [s.prompt_id for s in b]
    assert [s.id for s in a] == [f"req-{i:03d}" for i in range(1, 61)]
    share = expected_repeat_share(a)
    hand = (len(a) - distinct_prompt_count(a)) / len(a)
    assert share == hand
    assert 0.3 <= share <= 0.7


def test_different_seeds_change_the_stream() -> None:
    prompts = filter_benign_prompts(deepset_train())
    a = build_stream(prompts, seed=1)
    b = build_stream(prompts, seed=2)
    assert [s.prompt_id for s in a] != [s.prompt_id for s in b]
