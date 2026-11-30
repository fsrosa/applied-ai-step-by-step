"""Descriptive statistics and confidence intervals. Empty input gives `None`, never raises."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np


def mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return math.fsum(values) / len(values)


def percentile(values: Sequence[float], q: float) -> float | None:
    """Linear interpolation between order statistics (Hyndman-Fan type 7, numpy "linear")."""
    if not values:
        return None
    if not 0 <= q <= 100:
        raise ValueError(f"percentile q must be within [0, 100], got {q}")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    fraction = position - low
    return ordered[low] + (ordered[high] - ordered[low]) * fraction


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for a binomial proportion."""
    if n <= 0:
        return None
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return max(0.0, centre - half), min(1.0, centre + half)


def bootstrap_ci(
    values: Sequence[float],
    stat: Callable[[Sequence[float]], float | None],
    seed: int,
    n_resamples: int = 2000,
    level: float = 0.95,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval; deterministic for a given seed."""
    if not values:
        return None
    rng = np.random.default_rng(seed)
    data = np.asarray(values, dtype=float)
    estimates: list[float] = []
    for _ in range(n_resamples):
        resample = data[rng.integers(0, len(data), len(data))]
        value = stat(resample.tolist())
        if value is not None:
            estimates.append(value)
    tail = (1 - level) / 2 * 100
    low, high = percentile(estimates, tail), percentile(estimates, 100 - tail)
    if low is None or high is None:
        return None
    return low, high
