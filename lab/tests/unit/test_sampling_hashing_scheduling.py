from collections import Counter
from dataclasses import dataclass

import pytest

from lab.domain.hashing import config_hash, request_hash
from lab.domain.models import upstream_id
from lab.domain.runs import mode_transition
from lab.domain.sampling import select_sample
from lab.domain.scheduling import interleave
from lab.domain.types import ChatRequest, Message
from tests.builders import config


@dataclass(frozen=True)
class Q:
    id: str
    stratum: str = ""


POOL = [Q(f"simple_{i}", "simple") for i in range(400)] + [
    Q(f"multiple_{i}", "multiple") for i in range(200)
]


class TestSampling:
    def test_growing_the_sample_keeps_every_earlier_sample(self) -> None:
        small = select_sample(POOL, 50, seed=11, stratify=True)
        large = select_sample(POOL, 200, seed=11, stratify=True)
        assert large[:50] == small

    def test_stratified_sample_is_balanced(self) -> None:
        picked = select_sample(POOL, 100, seed=11, stratify=True)
        assert Counter(q.stratum for q in picked) == {"simple": 50, "multiple": 50}

    def test_input_order_does_not_change_the_selection(self) -> None:
        assert select_sample(POOL, 20, 3, False) == select_sample(
            list(reversed(POOL)), 20, 3, False
        )

    def test_different_seeds_pick_different_samples(self) -> None:
        assert select_sample(POOL, 20, 1, False) != select_sample(POOL, 20, 2, False)

    def test_asking_for_more_than_exists_returns_everything(self) -> None:
        assert len(select_sample(POOL[:10], 50, 1, True)) == 10

    def test_duplicate_ids_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            select_sample([Q("a"), Q("a")], 1, 1, False)


class TestConfigHash:
    def test_is_stable(self) -> None:
        assert config_hash(config()) == config_hash(config())
        assert len(config_hash(config())) == 16

    @pytest.mark.parametrize(
        "change",
        [
            {"variant_version": "2"},
            {"variant_params": {"n_tools": 48}},
            {"roles": {"generator": "chat-small-backup"}},
            {"upstreams": {"chat-small": "muse-wonder-1.0"}},
            {"dataset_revision": "other"},
        ],
    )
    def test_changes_with_anything_that_changes_the_measurement(
        self, change: dict[str, object]
    ) -> None:
        assert config_hash(config(**change)) != config_hash(config())

    def test_request_hash_ignores_the_role_label(self) -> None:
        msgs = (Message(role="user", content="What is 5!?"),)
        a = ChatRequest(role="generator", alias="chat-small", messages=msgs)
        b = ChatRequest(role="judge", alias="chat-small", messages=msgs)
        c = ChatRequest(role="generator", alias="chat-small", messages=msgs, temperature=0.7)
        assert request_hash(a) == request_hash(b) != request_hash(c)


class TestInterleave:
    def test_covers_every_pair_exactly_once(self) -> None:
        order = interleave(["a", "b", "c"], ["s1", "s2", "s3", "s4"], seed=5)
        assert sorted(order) == sorted((v, s) for v in "abc" for s in ["s1", "s2", "s3", "s4"])

    def test_variants_share_each_sample_window_and_order_is_seeded(self) -> None:
        order = interleave(["a", "b", "c"], ["s1", "s2"], seed=5)
        assert {s for _, s in order[:3]} == {"s1"}
        assert order == interleave(["a", "b", "c"], ["s1", "s2"], seed=5)


class TestUpstreamId:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("openai/deepseek-v4.1-flash", "deepseek-v4.1-flash"),
            ("huggingface/BAAI/bge-reranker-base", "BAAI/bge-reranker-base"),
            ("BAAI/bge-reranker-base", "BAAI/bge-reranker-base"),
            ("gpt-6-luna", "gpt-6-luna"),
        ],
    )
    def test_strips_only_the_litellm_provider_prefix(self, raw: str, expected: str) -> None:
        assert upstream_id(raw) == expected


class TestModeTransition:
    def test_fake_records_never_count_as_live(self) -> None:
        assert mode_transition("fake", "live") == "reset"

    def test_live_measurements_are_not_overwritten_by_fake_runs(self) -> None:
        assert mode_transition("live", "fake") == "refuse"
        assert mode_transition("live", "fake", force=True) == "reset"

    def test_same_mode_resumes(self) -> None:
        assert mode_transition("live", "live") == "reuse"
        assert mode_transition(None, "fake") == "reuse"
