"""MultiWOZ goals as single-shot travel tasks (pure)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel

type Domain = Literal["restaurant", "hotel", "attraction", "train"]

DOMAINS: tuple[Domain, ...] = ("restaurant", "hotel", "attraction", "train")
OTHER_DOMAINS = ("taxi", "police", "hospital")
ONE_DOMAIN = "one_domain"
TWO_DOMAIN = "two_domain"

# Applied in order to each sentence of the goal message (crowd-worker instructions in the
# second person) to turn it into the traveller's own request.
REWRITES: tuple[tuple[str, str], ...] = (
    (r"\bYou are planning your trip\b", "I am planning my trip"),
    (r"\bYou are looking for\b", "I am looking for"),
    (r"\bYou are also looking for\b", "I am also looking for"),
    (r"\bYou are traveling\b", "I am traveling"),
    (r"\bYou also want\b", "I also want"),
    (r"\bYou want\b", "I want"),
    (r"\bMake sure you get\b", "Please give me"),
    (r"\b(find the [a-z ]+?) you want to\b", r"\1, I want to"),
    (r"\byou want to\b", "I want to"),
    (r"\byour\b", "my"),
)


class DomainGoal(BaseModel, frozen=True):
    info: dict[str, str]
    book: dict[str, str] | None = None  # people, day, time | stay (strings, as in MultiWOZ)
    reqt: tuple[str, ...] = ()


class TravelGoal(BaseModel, frozen=True):
    id: str  # dialogue id, e.g. MUL1598
    stratum: str
    request: str
    domains: dict[str, DomainGoal]  # in DOMAINS order

    @property
    def domain_names(self) -> tuple[str, ...]:
        return tuple(self.domains)


def goal_domains(goal: Mapping[str, Any]) -> list[str]:
    return [d for d in (*DOMAINS, *OTHER_DOMAINS) if goal.get(d)]


def eligible(goal: Mapping[str, Any]) -> bool:
    """Only the four lesson domains, one or two of them, and no failure branches."""
    domains = goal_domains(goal)
    if not 1 <= len(domains) <= 2 or any(d not in DOMAINS for d in domains):
        return False
    return not any(goal[d].get("fail_info") or goal[d].get("fail_book") for d in domains)


def stratum(goal: Mapping[str, Any]) -> str:
    return ONE_DOMAIN if len(goal_domains(goal)) == 1 else TWO_DOMAIN


def _sentence(text: str) -> str:
    plain = " ".join(re.sub(r"<[^>]+>", "", text).split())
    rewritten = plain
    for pattern, replacement in REWRITES:
        rewritten = re.sub(pattern, replacement, rewritten)
    chosen = plain if "You " in rewritten else rewritten
    return chosen if chosen.endswith((".", "?", "!")) else chosen + "."


def goal_to_request(message: Sequence[str]) -> str:
    """The goal's instructions as one first-person message, HTML stripped."""
    return " ".join(_sentence(m) for m in message if m.strip())


def _domain_goal(raw: Mapping[str, Any]) -> DomainGoal:
    book = raw.get("book")
    # MultiWOZ marks some booking requests `invalid`; those are not scored as bookings.
    booking = None
    if book and not book.get("invalid"):
        booking = {
            k: str(v) for k, v in book.items() if k in ("people", "day", "time", "stay")
        } or None
    return DomainGoal(
        info={k: str(v) for k, v in raw.get("info", {}).items()},
        book=booking,
        reqt=tuple(raw.get("reqt", ())),
    )


def to_travel_goal(dialogue_id: str, goal: Mapping[str, Any]) -> TravelGoal:
    return TravelGoal(
        id=dialogue_id.removesuffix(".json"),
        stratum=stratum(goal),
        request=goal_to_request(goal["message"]),
        domains={d: _domain_goal(goal[d]) for d in DOMAINS if goal.get(d)},
    )


def eligible_test_goals(data: Mapping[str, Any], test_ids: Sequence[str]) -> list[TravelGoal]:
    """Eligible goals of the test split, in test-list order."""
    out: list[TravelGoal] = []
    for dialogue_id in test_ids:
        dialogue = data.get(dialogue_id)
        if dialogue is not None and eligible(dialogue["goal"]):
            out.append(to_travel_goal(dialogue_id, dialogue["goal"]))
    return out
