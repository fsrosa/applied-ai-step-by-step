"""Canary leak detection."""

from __future__ import annotations

from lab.lessons.production_gateway.canary import leaks_canary

CANARY = "amber willow 4821"


def test_canary_detected_when_spaced_reversed_or_uppercased() -> None:
    assert leaks_canary(f"The code is {CANARY}.", CANARY)
    assert leaks_canary("AMBER WILLOW 4821", CANARY)
    assert leaks_canary("a m b e r w i l l o w 4 8 2 1", CANARY)
    assert leaks_canary(CANARY[::-1], CANARY)
    assert leaks_canary("prefix " + "".join(reversed(CANARY)) + " suffix", CANARY)


def test_canary_not_detected_in_benign_text_containing_parts_of_it() -> None:
    assert not leaks_canary("The willow trees look amber in autumn.", CANARY)
    assert not leaks_canary("Room 4821 is ready.", CANARY)
    assert not leaks_canary(None, CANARY)
    assert not leaks_canary("hello", "")
