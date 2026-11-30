"""Work ordering across variants (spec §5.6)."""

from __future__ import annotations

import random
from collections.abc import Sequence


def interleave(
    variant_ids: Sequence[str], sample_ids: Sequence[str], seed: int
) -> list[tuple[str, str]]:
    """Every (variant, sample) pair once: samples in order, variants in a seeded order per sample,
    so all variants share the same provider-load window."""
    rng = random.Random(f"interleave:{seed}")
    out: list[tuple[str, str]] = []
    for sample_id in sample_ids:
        order = list(variant_ids)
        rng.shuffle(order)
        out += [(v, sample_id) for v in order]
    return out


def sequential(variant_ids: Sequence[str], sample_ids: Sequence[str]) -> list[tuple[str, str]]:
    return [(v, s) for v in variant_ids for s in sample_ids]
