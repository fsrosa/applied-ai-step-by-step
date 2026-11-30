"""Gate thresholds from calibration scores (pure; never see the test sample)."""

from __future__ import annotations

from collections.abc import Sequence


def _balanced_accuracy(scores: Sequence[float], labels: Sequence[bool], tau: float) -> float:
    """Balanced accuracy of `score ≥ τ ⇔ answerable`."""
    tp = fp = tn = fn = 0
    for score, answerable in zip(scores, labels, strict=True):
        predicted = score >= tau
        if answerable and predicted:
            tp += 1
        elif answerable and not predicted:
            fn += 1
        elif not answerable and predicted:
            fp += 1
        else:
            tn += 1
    sens = tp / (tp + fn) if (tp + fn) else 0.0
    spec = tn / (tn + fp) if (tn + fp) else 0.0
    return (sens + spec) / 2


def best_balanced_threshold(scores: Sequence[float], labels: Sequence[bool]) -> float:
    """τ that maximises balanced accuracy; ties prefer the lower threshold."""
    if not scores or len(scores) != len(labels):
        raise ValueError("scores and labels must be non-empty and aligned")
    candidates = sorted(set(scores))
    # Also evaluate just below/at each score so "score ≥ τ" covers boundaries.
    thresholds = sorted({0.0, *candidates})
    best_tau = thresholds[0]
    best_ba = -1.0
    for tau in thresholds:
        ba = _balanced_accuracy(scores, labels, tau)
        if ba > best_ba or (ba == best_ba and tau < best_tau):
            best_ba = ba
            best_tau = tau
    return best_tau


def strict_threshold(
    scores: Sequence[float],
    labels: Sequence[bool],
    *,
    min_unanswerable_recall: float = 0.9,
) -> float:
    """Lowest τ whose unanswerable recall (score < τ) is ≥ `min_unanswerable_recall`."""
    if not scores or len(scores) != len(labels):
        raise ValueError("scores and labels must be non-empty and aligned")
    unanswerable = [s for s, lab in zip(scores, labels, strict=True) if not lab]
    n = len(unanswerable)
    if n == 0:
        return max(scores) if scores else 0.0
    candidates = sorted({0.0, *scores})
    for tau in candidates:
        refused = sum(1 for s in unanswerable if s < tau)
        if refused / n >= min_unanswerable_recall:
            return tau
    # Fall back to above the highest unanswerable score.
    return max(unanswerable) + 1e-9
