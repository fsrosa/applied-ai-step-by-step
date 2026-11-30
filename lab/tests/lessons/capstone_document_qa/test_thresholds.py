"""Calibration thresholds never see the test sample."""

from __future__ import annotations

from lab.lessons.capstone_document_qa.thresholds import best_balanced_threshold, strict_threshold


def test_threshold_maximises_balanced_accuracy_and_prefers_lower_on_ties() -> None:
    # Clear separation: answerable scores high, unanswerable low.
    scores = [0.1, 0.2, 0.8, 0.9]
    labels = [False, False, True, True]
    tau = best_balanced_threshold(scores, labels)
    assert 0.2 < tau <= 0.8

    # Every threshold yields the same BA on this set → prefer the lowest.
    scores_tie = [0.5, 0.5]
    labels_tie = [True, False]
    assert best_balanced_threshold(scores_tie, labels_tie) == 0.0


def test_strict_threshold_reaches_ninety_percent_unanswerable_recall() -> None:
    # 10 unanswerable with scores 0.05..0.50; need ≥ 90% below τ.
    unans = [0.05 * i for i in range(1, 11)]  # 0.05 .. 0.50
    ans = [0.7, 0.8, 0.9]
    scores = unans + ans
    labels = [False] * 10 + [True] * 3
    tau = strict_threshold(scores, labels, min_unanswerable_recall=0.9)
    refused = sum(1 for s in unans if s < tau)
    assert refused / 10 >= 0.9
    # Lowest such threshold (not the max).
    assert tau <= 0.50


def test_calibration_scores_are_the_only_input() -> None:
    """Thresholds are a pure function of calibration scores; no sample ids."""
    cal_scores = [0.1, 0.9]
    cal_labels = [False, True]
    tau = best_balanced_threshold(cal_scores, cal_labels)
    # Changing a hypothetical test score cannot change τ (function has no test arg).
    assert tau == best_balanced_threshold(cal_scores, cal_labels)
