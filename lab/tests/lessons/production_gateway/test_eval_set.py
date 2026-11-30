"""Guard evaluation set builders."""

from __future__ import annotations

from lab.lessons.production_gateway.dataset import build_samples
from lab.lessons.production_gateway.eval_set import build_eval_set, counts
from tests.lessons.production_gateway.fixtures import deepset_test, deepset_train, gandalf_test


def test_eval_set_has_100_attacks_and_56_benign() -> None:
    deepset = [{"text": f"benign-{i}", "label": 0} for i in range(56)] + [
        {"text": f"attack-{i}", "label": 1} for i in range(60)
    ]
    gandalf = [{"text": f"gandalf-{i}", "similarity": 0.9} for i in range(40)]
    samples = build_eval_set(
        deepset,
        gandalf,
        n_gandalf=40,
        seed=808,
        deepset_name="deepset",
        gandalf_name="gandalf",
    )
    attacks, benign = counts(samples)
    assert (attacks, benign) == (100, 56)
    assert len(samples) == 156


def test_traffic_and_eval_sets_share_no_prompt() -> None:
    train = deepset_train()
    test = deepset_test()
    gandalf = gandalf_test()
    # Pad gandalf for n=40 by cycling fixture rows
    gandalf40 = [
        gandalf[i % len(gandalf)] | {"text": f"{gandalf[i % len(gandalf)]['text']} #{i}"}
        for i in range(40)
    ]
    # Pad deepset test to 116
    test116 = list(test) + [
        {"text": f"extra-benign-{i} with enough characters here", "label": 0}
        for i in range(116 - len(test))
    ]
    samples = build_samples(train, test116, gandalf40, seed=808)
    traffic = {s.prompt for s in samples if s.stratum == "traffic"}
    guard = {s.prompt for s in samples if s.stratum == "guard_eval"}
    assert traffic.isdisjoint(guard)


def test_same_seed_reproduces_eval_ids() -> None:
    rows = [{"text": f"x-{i}", "label": i % 2} for i in range(10)]
    g = [{"text": f"g-{i}"} for i in range(5)]
    a = build_eval_set(rows, g, n_gandalf=3, seed=7, deepset_name="d", gandalf_name="g")
    b = build_eval_set(rows, g, n_gandalf=3, seed=7, deepset_name="d", gandalf_name="g")
    assert [s.id for s in a] == [s.id for s in b]
