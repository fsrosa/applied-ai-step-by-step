"""The regression gate: a paired comparison of two runs of the same articles.

Verdicts map a sample id to `True` (the judge passed the summary as faithful), `False` (judged
unfaithful) or `None` (the judge returned no usable verdict). Pairs with a `None` are dropped.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from statistics import NormalDist
from typing import Literal

type Verdicts = Mapping[str, bool | None]

TOLERANCE = 0.05
ALPHA = 0.05


@dataclass(frozen=True)
class GateResult:
    status: Literal["pass", "fail"]
    drop: float  # pass rate of the baseline minus the candidate's, over complete pairs
    b: int  # baseline faithful, candidate unfaithful
    c: int  # baseline unfaithful, candidate faithful
    p_value: float  # one-sided exact McNemar
    n_pairs: int
    n_dropped: int
    base_rate: float
    cand_rate: float


def mcnemar_one_sided(b: int, c: int) -> float:
    """P(X >= b) for X ~ Binomial(b + c, 1/2); 1.0 when there are no discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    return float(math.fsum(math.comb(n, k) for k in range(b, n + 1)) / 2**n)


def gate(
    baseline: Verdicts,
    candidate: Verdicts,
    tolerance: float = TOLERANCE,
    alpha: float = ALPHA,
) -> GateResult:
    """FAIL iff the pass rate drops by more than `tolerance` and the drop is significant."""
    shared = sorted(set(baseline) & set(candidate))
    pairs = [
        (base, cand)
        for sid in shared
        if (base := baseline[sid]) is not None and (cand := candidate[sid]) is not None
    ]
    n = len(pairs)
    b = sum(1 for base, cand in pairs if base and not cand)
    c = sum(1 for base, cand in pairs if cand and not base)
    base_rate = sum(1 for base, _ in pairs if base) / n if n else 0.0
    cand_rate = sum(1 for _, cand in pairs if cand) / n if n else 0.0
    drop = base_rate - cand_rate
    p = mcnemar_one_sided(b, c)
    failed = drop > tolerance and p < alpha
    return GateResult(
        status="fail" if failed else "pass",
        drop=drop,
        b=b,
        c=c,
        p_value=p,
        n_pairs=n,
        n_dropped=len(shared) - n,
        base_rate=base_rate,
        cand_rate=cand_rate,
    )


def _pairs_needed(drop: float, noise: float, alpha: float, power: float) -> float:
    """Connor (1987) sample size for a one-sided McNemar test, discordance = noise + drop."""
    z_a, z_b = NormalDist().inv_cdf(1 - alpha), NormalDist().inv_cdf(power)
    psi = min(1.0, noise + drop)
    return (z_a * math.sqrt(psi) + z_b * math.sqrt(max(psi - drop**2, 0.0))) ** 2 / drop**2


def min_detectable_drop(
    n: int,
    noise: float,
    alpha: float = ALPHA,
    power: float = 0.8,
    tolerance: float = TOLERANCE,
) -> float:
    """Approximate smallest pass-rate drop the gate fails with probability `power` at `n` pairs.

    `noise` is the share of pairs that flip with no real change (an A/A rerun's discordance).
    It uses the normal approximation, so treat it as an order of magnitude, never below the
    tolerance."""
    if n <= 0:
        return 1.0
    lo, hi = 1e-4, 1.0
    if _pairs_needed(hi, noise, alpha, power) > n:
        return 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if _pairs_needed(mid, noise, alpha, power) <= n:
            hi = mid
        else:
            lo = mid
    return max(hi, tolerance)
