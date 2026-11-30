"""Rules for reusing cached runs."""

from __future__ import annotations

from typing import Literal

from lab.domain.types import Mode

type Transition = Literal["reuse", "reset", "refuse"]


def mode_transition(existing: Mode | None, new: Mode, *, force: bool = False) -> Transition:
    """Records from one mode never count for another. A live run replaces fake or replayed
    records; a fake or replay run never overwrites live measurements unless forced."""
    if existing is None:
        return "reuse"
    if force:
        return "reset"
    if existing == new:
        return "reuse"
    if existing == "live":
        return "refuse"
    return "reset"
