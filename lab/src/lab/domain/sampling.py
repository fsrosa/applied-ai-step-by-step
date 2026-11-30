"""Deterministic sample selection (spec §5.4). The selection for `n` is always a prefix of the
selection for any larger `n`, so growing the sample reuses every cached record."""

from __future__ import annotations

import random
from collections import defaultdict
from collections.abc import Sequence
from typing import Protocol


class Selectable(Protocol):
    @property
    def id(self) -> str: ...
    @property
    def stratum(self) -> str: ...


def selection_order[S: Selectable](samples: Sequence[S], seed: int, stratify: bool) -> list[S]:
    """The full seeded permutation; `select_sample` takes its first n."""
    by_id = sorted(samples, key=lambda s: s.id)
    ids = [s.id for s in by_id]
    if len(set(ids)) != len(ids):
        raise ValueError("sample ids must be unique")
    if not stratify:
        random.Random(f"{seed}").shuffle(by_id)
        return by_id
    strata: dict[str, list[S]] = defaultdict(list)
    for s in by_id:
        strata[s.stratum].append(s)
    queues = []
    for name in sorted(strata):
        members = strata[name]
        random.Random(f"{seed}:{name}").shuffle(members)
        queues.append(members)
    out: list[S] = []
    for i in range(max(len(q) for q in queues)):
        out += [q[i] for q in queues if i < len(q)]
    return out


def select_sample[S: Selectable](
    samples: Sequence[S], n: int, seed: int, stratify: bool
) -> list[S]:
    if n < 0:
        raise ValueError("sample size must not be negative")
    return selection_order(samples, seed, stratify)[:n]
