"""Deterministic scoring against the MultiWOZ databases."""

from __future__ import annotations

import json

from lab.lessons.multi_agent_supervisor_mcp.scoring import score
from tests.lessons.multi_agent_supervisor_mcp.fixtures import event, goal, output, ref, tools


def test_a_booking_for_the_wrong_day_fails_the_domain() -> None:
    g = goal("SNG01884")
    book = event("book_hotel", name="allenbell", people=1, day="monday", stay=5)
    reply = f"I booked Allenbell. Reference: {ref(book.result)}."
    assert score(g, output(reply, book))["solved"] is False


def test_requested_phone_is_found_with_any_spacing() -> None:
    g = goal("SNG1066")
    find = event("find_attractions", area="north", type="boat")
    rows = json.loads(find.result)["results"]
    name = rows[0]["name"]
    get = event("get_attraction", name=name)
    details = json.loads(get.result)
    phone = details["phone"]
    spaced = f"{phone[:5]} {phone[5:]}"
    fee = details.get("entrance fee", "?")
    reply = f"{name} is a boat in the north. Phone {spaced}. Entrance fee {fee}."
    assert score(g, output(reply, find, get))["solved"] is True


def test_train_must_arrive_before_the_requested_time() -> None:
    g = goal("MUL1598")
    all_trains = json.loads(tools().find_trains("bishops stortford", "cambridge", "tuesday"))[
        "results"
    ]
    late = next(r for r in all_trains if r["arriveBy"] > "12:45")
    book_t = event("book_train", train_id=late["trainID"], people=1)
    book_r = event("book_restaurant", name="hakka", people=1, day="tuesday", time="16:45")
    reply = (
        f"Hakka Reference: {ref(book_r.result)}. "
        f"Train {late['trainID']} Reference: {ref(book_t.result)}."
    )
    assert score(g, output(reply, book_r, book_t))["solved"] is False


def test_attraction_named_in_reply_satisfies_area_and_type() -> None:
    g = goal("SNG1066")
    find = event("find_attractions", area="north", type="boat")
    name = json.loads(find.result)["results"][0]["name"]
    get = event("get_attraction", name=name)
    details = json.loads(get.result)
    reply = (
        f"Try {name}. Phone: {details['phone']}. Entrance fee: {details.get('entrance fee', '?')}."
    )
    assert score(g, output(reply, find, get))["solved"] is True


def test_two_domain_task_is_solved_only_if_both_domains_are() -> None:
    g = goal("MUL1598")
    book_r = event("book_restaurant", name="hakka", people=1, day="tuesday", time="16:45")
    book_t = event("book_train", train_id="TR8192", people=1)
    only_r = output(f"Hakka booked. Reference: {ref(book_r.result)}.", book_r)
    assert score(g, only_r)["solved"] is False
    both = output(
        f"Hakka Reference: {ref(book_r.result)}. Train TR8192 Reference: {ref(book_t.result)}.",
        book_r,
        book_t,
    )
    assert score(g, both)["solved"] is True
