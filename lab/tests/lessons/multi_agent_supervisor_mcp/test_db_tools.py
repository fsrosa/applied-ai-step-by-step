"""Database search and deterministic booking references."""

from __future__ import annotations

import json

from lab.lessons.multi_agent_supervisor_mcp.tools import booking_ref
from tests.lessons.multi_agent_supervisor_mcp.fixtures import db, tools


def test_booking_reference_is_deterministic() -> None:
    args = {"name": "hotel name", "people": 2, "day": "monday", "stay": 3}
    assert booking_ref("hotel", args) == booking_ref("hotel", dict(reversed(args.items())))
    assert booking_ref("hotel", args) != booking_ref("restaurant", args)


def test_find_hotels_filters_by_area_and_stars() -> None:
    result = json.loads(tools().find_hotels(area="east", stars="4", parking="yes", internet="yes"))
    assert result["matches"] >= 1
    assert all(r["area"] == "east" for r in result["results"])


def test_book_restaurant_returns_reference() -> None:
    out = tools().book_restaurant("yu garden", 1, "tuesday", "16:45")
    assert out.startswith("Booked") and "Reference:" in out


def test_train_search_respects_arrive_by() -> None:
    result = json.loads(
        tools().find_trains(
            departure="bishops stortford",
            destination="cambridge",
            day="tuesday",
            arrive_by="12:45",
        )
    )
    assert result["matches"] >= 1
    assert all(r["arriveBy"] <= "12:45" for r in result["results"])


def test_unknown_venue_is_an_error() -> None:
    assert tools().get_hotel("no such place").startswith("Error:")


def test_db_has_fixture_venues() -> None:
    assert db().venue("attraction", "cambridge university botanic gardens") is not None
