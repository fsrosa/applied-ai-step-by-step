"""Goal eligibility, strata and first-person rewrite."""

from __future__ import annotations

from lab.lessons.multi_agent_supervisor_mcp.goals import (
    ONE_DOMAIN,
    TWO_DOMAIN,
    eligible,
    goal_to_request,
    stratum,
    to_travel_goal,
)
from tests.lessons.multi_agent_supervisor_mcp.fixtures import goal, raw


def test_goal_message_becomes_a_first_person_request() -> None:
    g = goal("MUL1598")
    assert "You " not in g.request
    assert "I am looking for" in g.request or "I am planning" in g.request
    assert "<span" not in g.request
    assert "chinese" in g.request.lower()


def test_goals_with_failure_branches_are_excluded() -> None:
    bad = {
        "restaurant": {
            "info": {"area": "north"},
            "fail_info": {"area": "south"},
            "book": {},
            "fail_book": {},
        },
        "hotel": {},
        "attraction": {},
        "train": {},
        "message": ["You are looking for a restaurant"],
        "taxi": {},
        "police": {},
        "hospital": {},
    }
    assert not eligible(bad)


def test_fixture_strata_are_balanced() -> None:
    goals = [to_travel_goal(i, raw()["dialogues"][i]["goal"]) for i in raw()["test_ids"]]
    ones = [g for g in goals if g.stratum == ONE_DOMAIN]
    twos = [g for g in goals if g.stratum == TWO_DOMAIN]
    assert len(ones) == 2 and len(twos) == 2


def test_stratum_follows_domain_count() -> None:
    g = raw()["dialogues"]["SNG1066.json"]["goal"]
    assert stratum(g) == ONE_DOMAIN
    assert stratum(raw()["dialogues"]["MUL1598.json"]["goal"]) == TWO_DOMAIN


def test_invalid_book_is_not_scored_as_a_booking() -> None:
    g = goal("MUL1598")
    assert "train" in g.domains
    assert g.domains["train"].book is None  # book.invalid was true
    g2 = goal("PMUL2859")
    assert g2.domains["hotel"].book is None


def test_goal_to_request_keeps_sentence_when_you_remains() -> None:
    # Unmatched second-person forms keep the original sentence (spec §3.2).
    text = goal_to_request(["You yourself should confirm the booking"])
    assert "You yourself" in text or "I " in text
