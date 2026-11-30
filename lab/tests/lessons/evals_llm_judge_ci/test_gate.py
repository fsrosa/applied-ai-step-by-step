from __future__ import annotations

import math

import pytest

from lab.lessons.evals_llm_judge_ci.gate import gate, mcnemar_one_sided, min_detectable_drop


def _runs(
    both_pass: int, b: int, c: int, both_fail: int
) -> tuple[dict[str, bool | None], dict[str, bool | None]]:
    """Paired verdicts (True = judged faithful) with `b` new failures and `c` new passes."""
    base: dict[str, bool | None] = {}
    cand: dict[str, bool | None] = {}
    groups = (
        (both_pass, True, True),
        (b, True, False),
        (c, False, True),
        (both_fail, False, False),
    )
    i = 0
    for count, x, y in groups:
        for _ in range(count):
            base[f"a{i}"], cand[f"a{i}"] = x, y
            i += 1
    return base, cand


def test_a_large_significant_drop_fails_the_gate() -> None:
    base, cand = _runs(80, 9, 1, 10)
    result = gate(base, cand)
    assert result.status == "fail"
    assert result.drop == pytest.approx(0.08)
    assert (result.b, result.c, result.n_pairs) == (9, 1, 100)
    assert result.p_value == pytest.approx(11 / 1024)


def test_a_drop_below_the_tolerance_passes_even_when_significant() -> None:
    base, cand = _runs(90, 6, 0, 4)
    result = gate(base, cand, tolerance=0.07)
    assert result.p_value < 0.05
    assert result.status == "pass"


def test_a_large_drop_that_is_not_significant_passes() -> None:
    base, cand = _runs(10, 6, 4, 0)
    result = gate(base, cand)
    assert result.drop == pytest.approx(0.10)
    assert result.p_value > 0.05
    assert result.status == "pass"


def test_identical_runs_pass_with_p_equal_to_one() -> None:
    base, _ = _runs(70, 0, 0, 13)
    result = gate(base, dict(base))
    assert (result.status, result.drop, result.p_value) == ("pass", 0.0, 1.0)


def test_pairs_with_a_missing_verdict_are_dropped_and_counted() -> None:
    base, cand = _runs(10, 2, 0, 0)
    base["a0"] = None
    cand["a1"] = None
    cand["only-in-candidate"] = True
    result = gate(base, cand)
    assert (result.n_pairs, result.n_dropped) == (10, 2)


def test_an_improvement_never_fails_the_gate() -> None:
    base, cand = _runs(50, 0, 20, 30)
    assert gate(base, cand).status == "pass"


def test_exact_mcnemar_matches_the_binomial_tail() -> None:
    assert mcnemar_one_sided(0, 0) == 1.0
    assert mcnemar_one_sided(5, 0) == pytest.approx(1 / 32)
    assert mcnemar_one_sided(3, 3) == pytest.approx(sum(math.comb(6, k) for k in (3, 4, 5, 6)) / 64)


def test_min_detectable_drop_matches_connor_for_one_way_flips() -> None:
    # Connor (1987), psi = delta = 0.10, alpha 0.05 one-sided, power 0.8: about 60 pairs.
    assert min_detectable_drop(60, noise=0.0) == pytest.approx(0.10, abs=0.005)


def test_noise_and_fewer_pairs_raise_the_detectable_drop() -> None:
    quiet = min_detectable_drop(83, noise=0.0)
    noisy = min_detectable_drop(83, noise=0.15)
    assert noisy > quiet
    assert min_detectable_drop(40, noise=0.15) > noisy


def test_the_detectable_drop_is_never_below_the_tolerance() -> None:
    assert min_detectable_drop(100_000, noise=0.0) == 0.05
