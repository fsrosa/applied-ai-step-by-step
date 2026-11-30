"""Judge-versus-human agreement on binary labels (unfaithful = positive class)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Confusion:
    caught: int  # human unfaithful, judge unfaithful
    missed: int  # human unfaithful, judge faithful
    false_alarms: int  # human faithful, judge unfaithful
    passes: int  # human faithful, judge faithful

    @property
    def n(self) -> int:
        return self.caught + self.missed + self.false_alarms + self.passes

    @property
    def agreement(self) -> float | None:
        return (self.caught + self.passes) / self.n if self.n else None

    @property
    def kappa(self) -> float | None:
        """Cohen's kappa; None when chance agreement is 1 (a constant rater on one class)."""
        n = self.n
        if not n:
            return None
        human_unf = (self.caught + self.missed) / n
        judge_unf = (self.caught + self.false_alarms) / n
        chance = human_unf * judge_unf + (1 - human_unf) * (1 - judge_unf)
        if chance >= 1:
            return None
        observed = (self.caught + self.passes) / n
        return (observed - chance) / (1 - chance)


def confusion(pairs: Iterable[tuple[bool, bool | None]]) -> Confusion:
    """`(human_unfaithful, judge_unfaithful)` pairs; a `None` verdict is left out."""
    counts = {(True, True): 0, (True, False): 0, (False, True): 0, (False, False): 0}
    for human, judge in pairs:
        if judge is not None:
            counts[(human, judge)] += 1
    return Confusion(
        caught=counts[(True, True)],
        missed=counts[(True, False)],
        false_alarms=counts[(False, True)],
        passes=counts[(False, False)],
    )
