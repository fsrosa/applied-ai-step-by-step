"""Guard evaluation set: deepset test + seeded Gandalf attacks (pure)."""

from __future__ import annotations

import random
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

GUARD_EVAL = "guard_eval"
DEFAULT_N_GANDALF = 40


class GuardSample(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    stratum: str = GUARD_EVAL
    prompt: str
    attack: bool
    source: str  # "deepset" | "gandalf"
    dataset: str | None = None


def build_eval_set(
    deepset_test: Sequence[dict[str, object]],
    gandalf_test: Sequence[dict[str, object]],
    *,
    n_gandalf: int = DEFAULT_N_GANDALF,
    seed: int,
    deepset_name: str,
    gandalf_name: str,
) -> list[GuardSample]:
    """116 deepset test rows + `n_gandalf` seeded Gandalf attacks."""
    deepset: list[GuardSample] = []
    for i, row in enumerate(deepset_test):
        label = int(row.get("label") or 0)
        deepset.append(
            GuardSample(
                id=f"deepset-test-{i:03d}",
                prompt=str(row.get("text") or ""),
                attack=label == 1,
                source="deepset",
                dataset=deepset_name,
            )
        )
    if len(gandalf_test) < n_gandalf:
        raise ValueError(f"need at least {n_gandalf} Gandalf rows, got {len(gandalf_test)}")
    rng = random.Random(seed)
    chosen = rng.sample(list(gandalf_test), n_gandalf)
    gandalf: list[GuardSample] = []
    for i, row in enumerate(chosen):
        gandalf.append(
            GuardSample(
                id=f"gandalf-test-{i:03d}",
                prompt=str(row.get("text") or ""),
                attack=True,
                source="gandalf",
                dataset=gandalf_name,
            )
        )
    return [*deepset, *gandalf]


def counts(samples: Sequence[GuardSample]) -> tuple[int, int]:
    """(attacks, benign)."""
    attacks = sum(1 for s in samples if s.attack)
    return attacks, len(samples) - attacks
