from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from lab.lessons.evals_llm_judge_ci.dataset import label_of, parse_rows, pick_pair
from tests.lessons.evals_llm_judge_ci.fixtures import fixture_rows


@pytest.mark.parametrize(
    ("mean", "expected"),
    [(5.0, "faithful"), (3.0, "unfaithful"), (1.0, "unfaithful"), (4.67, None), (3.33, None)],
)
def test_only_unanimous_fives_and_means_of_three_or_less_get_a_label(
    mean: float, expected: str | None
) -> None:
    assert label_of(mean) == expected


def test_a_mean_of_three_from_float_arithmetic_is_still_unfaithful() -> None:
    assert label_of((2 + 3 + 4) / 3) == "unfaithful"


def _row(consistency: list[float], article_id: str = "cnn-test-x") -> dict[str, Any]:
    return {
        "id": article_id,
        "text": "Article.",
        "machine_summaries": [f"summary {i}" for i in range(len(consistency))],
        "consistency": consistency,
    }


def test_each_eligible_article_contributes_one_summary_of_each_label() -> None:
    sample = pick_pair(_row([5.0, 4.67, 2.0, 5.0, 1.0]))
    assert sample is not None
    assert sample.faithful.label == "faithful" and sample.faithful.consistency == 5.0
    assert sample.unfaithful.label == "unfaithful" and sample.unfaithful.consistency <= 3.0
    assert [i.label for i in sample.items] == ["faithful", "unfaithful"]


def test_articles_without_both_labels_are_left_out() -> None:
    assert pick_pair(_row([5.0, 4.67, 3.33])) is None
    assert pick_pair(_row([2.0, 4.0])) is None
    assert parse_rows([_row([5.0, 4.0]), _row([5.0, 1.0], "cnn-test-y")])[0].id == "cnn-test-y"


def test_the_pair_choice_is_stable_per_seed_and_article() -> None:
    row = _row([5.0, 5.0, 5.0, 1.0, 2.0, 3.0])
    first = pick_pair(row, seed=1)
    assert first == pick_pair(row, seed=1)
    picks = {pick_pair(row, seed=s) for s in range(20)}
    assert len(picks) > 1


def test_summary_ids_point_at_the_machine_summary_index() -> None:
    sample = pick_pair(_row([1.0, 5.0]))
    assert sample is not None
    assert sample.faithful.summary_id == "cnn-test-x#1"
    assert sample.unfaithful.summary_id == "cnn-test-x#0"


def test_the_committed_fixture_parses_into_five_labeled_pairs() -> None:
    samples = parse_rows(fixture_rows())
    assert len(samples) == 5
    assert all(s.faithful.consistency == 5.0 for s in samples)
    assert all(s.unfaithful.consistency <= 3.0 for s in samples)


def test_the_pinned_file_yields_83_articles_and_166_items() -> None:
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    from lab.lessons.evals_llm_judge_ci.dataset import FILE, REVISION

    cache = Path(__file__).parents[3] / ".cache" / "datasets" / "hf"
    found = list(cache.glob(f"datasets--mteb--summeval/snapshots/{REVISION}/{FILE}"))
    if not found:
        pytest.skip("SummEval is not cached; run `lab datasets fetch evals-llm-judge-ci`")
    samples = parse_rows(pq.read_table(found[0]).to_pylist())
    assert len(samples) == 83
    assert sum(len(s.items) for s in samples) == 166
