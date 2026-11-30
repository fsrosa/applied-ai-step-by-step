"""The ten domain tools (pure, read-only). The in-process agent calls these methods directly;
each MCP server registers the same methods, so names, schemas and results are identical.

Bookings are stateless: a booking validates its arguments and returns a deterministic
reference, so one server can serve concurrent tasks and scoring reads bookings from the trace.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

from lab.lessons.multi_agent_supervisor_mcp.db import (
    Row,
    TravelDB,
    norm,
    parse_count,
    parse_day,
    parse_time,
)

MAX_ROWS = 5
MAX_PEOPLE = 20
MAX_NIGHTS = 14

TOOLS_BY_DOMAIN: dict[str, tuple[str, ...]] = {
    "restaurant": ("find_restaurants", "get_restaurant", "book_restaurant"),
    "hotel": ("find_hotels", "get_hotel", "book_hotel"),
    "attraction": ("find_attractions", "get_attraction"),
    "train": ("find_trains", "book_train"),
}
DOMAIN_OF_TOOL = {name: d for d, names in TOOLS_BY_DOMAIN.items() for name in names}
BOOKING_TOOLS = {"book_restaurant": "restaurant", "book_hotel": "hotel", "book_train": "train"}

SUMMARY_FIELDS = {
    "restaurant": ("name", "area", "food", "pricerange"),
    "hotel": ("name", "type", "area", "pricerange", "stars", "parking", "internet"),
    "attraction": ("name", "type", "area", "entrance fee"),
}
DETAIL_FIELDS = {
    "restaurant": ("name", "area", "food", "pricerange", "address", "postcode", "phone"),
    "hotel": (
        "name",
        "type",
        "area",
        "pricerange",
        "stars",
        "parking",
        "internet",
        "address",
        "postcode",
        "phone",
    ),
    "attraction": ("name", "type", "area", "entrance fee", "address", "postcode", "phone"),
}
TRAIN_FIELDS = (
    "trainID",
    "departure",
    "destination",
    "day",
    "leaveAt",
    "arriveBy",
    "duration",
    "price",
)


def booking_ref(domain: str, args: dict[str, Any]) -> str:
    canonical = json.dumps(args, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{domain}|{canonical}".encode()).hexdigest()[:8].upper()


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _pick(row: Row, fields: tuple[str, ...]) -> Row:
    return {f: row[f] for f in fields if f in row}


def _found(rows: list[Row], fields: tuple[str, ...]) -> str:
    return _dump({"matches": len(rows), "results": [_pick(r, fields) for r in rows[:MAX_ROWS]]})


def _people(value: object) -> int | None:
    n = parse_count(value)
    return n if n is not None and n <= MAX_PEOPLE else None


class TravelTools:
    """One instance per database. Every method returns text; errors start with `Error:`."""

    def __init__(self, db: TravelDB) -> None:
        self.db = db

    def method(self, name: str) -> Callable[..., str]:
        fn: Callable[..., str] = getattr(self, name)
        return fn

    def _venue(self, domain: str, name: str) -> Row | str:
        found = self.db.venues_named(domain, name)
        if not found:
            return f"Error: no {domain} called '{name}'."
        if len(found) > 1:
            names = ", ".join(r["name"] for r in found[:MAX_ROWS])
            return f"Error: '{name}' matches several venues ({names}); use the full name."
        return found[0]

    # restaurant

    def find_restaurants(
        self,
        area: str | None = None,
        food: str | None = None,
        pricerange: str | None = None,
        name: str | None = None,
    ) -> str:
        """Search Cambridge restaurants by area (centre, north, south, east, west), food type,
        price range (cheap, moderate, expensive) or name. Returns at most 5 matches."""
        rows = self.db.search(
            "restaurant", {"area": area, "food": food, "pricerange": pricerange, "name": name}
        )
        return _found(rows, SUMMARY_FIELDS["restaurant"])

    def get_restaurant(self, name: str) -> str:
        """Address, postcode, phone and other details of one restaurant."""
        row = self._venue("restaurant", name)
        return row if isinstance(row, str) else _dump(_pick(row, DETAIL_FIELDS["restaurant"]))

    def book_restaurant(self, name: str, people: int, day: str, time: str) -> str:
        """Book a table. `day` is a weekday name, `time` is HH:MM (24 h). Returns a booking
        reference or an error."""
        row = self._venue("restaurant", name)
        if isinstance(row, str):
            return row
        n, d, t = _people(people), parse_day(day), parse_time(time)
        if n is None or d is None or t is None:
            return "Error: people must be 1-20, day a weekday name, time HH:MM."
        args = {"name": row["name"], "people": n, "day": d, "time": t}
        ref = booking_ref("restaurant", args)
        return f"Booked a table at {row['name']} for {n} on {d} at {t}. Reference: {ref}."

    # hotel

    def find_hotels(
        self,
        area: str | None = None,
        pricerange: str | None = None,
        stars: str | None = None,
        type: str | None = None,
        parking: str | None = None,
        internet: str | None = None,
        name: str | None = None,
    ) -> str:
        """Search Cambridge places to stay by area, price range, stars (0-5), type (hotel or
        guesthouse), free parking (yes/no), free internet (yes/no) or name. Returns at most
        5 matches."""
        filters = {
            "area": area,
            "pricerange": pricerange,
            "stars": stars,
            "type": type,
            "parking": parking,
            "internet": internet,
            "name": name,
        }
        return _found(self.db.search("hotel", filters), SUMMARY_FIELDS["hotel"])

    def get_hotel(self, name: str) -> str:
        """Address, postcode, phone and other details of one place to stay."""
        row = self._venue("hotel", name)
        return row if isinstance(row, str) else _dump(_pick(row, DETAIL_FIELDS["hotel"]))

    def book_hotel(self, name: str, people: int, day: str, stay: int) -> str:
        """Book a stay. `day` is the weekday of arrival, `stay` the number of nights. Returns a
        booking reference or an error."""
        row = self._venue("hotel", name)
        if isinstance(row, str):
            return row
        n, d, nights = _people(people), parse_day(day), parse_count(stay)
        if n is None or d is None or nights is None or nights > MAX_NIGHTS:
            return "Error: people must be 1-20, day a weekday name, stay 1-14 nights."
        args = {"name": row["name"], "people": n, "day": d, "stay": nights}
        ref = booking_ref("hotel", args)
        return f"Booked {row['name']} for {n} from {d}, {nights} nights. Reference: {ref}."

    # attraction

    def find_attractions(
        self, area: str | None = None, type: str | None = None, name: str | None = None
    ) -> str:
        """Search Cambridge attractions by area, type (museum, college, park, theatre,
        architecture, nightclub, cinema, boat, swimmingpool, concerthall, entertainment) or
        name. Returns at most 5 matches."""
        rows = self.db.search("attraction", {"area": area, "type": type, "name": name})
        return _found(rows, SUMMARY_FIELDS["attraction"])

    def get_attraction(self, name: str) -> str:
        """Address, postcode, phone, entrance fee and other details of one attraction."""
        row = self._venue("attraction", name)
        return row if isinstance(row, str) else _dump(_pick(row, DETAIL_FIELDS["attraction"]))

    # train

    def find_trains(
        self,
        departure: str,
        destination: str,
        day: str,
        leave_after: str | None = None,
        arrive_by: str | None = None,
    ) -> str:
        """Search trains between two stations on a weekday, optionally leaving at or after
        `leave_after` and arriving by `arrive_by` (HH:MM). Returns at most 5 trains, earliest
        departure first."""
        after = parse_time(leave_after) if leave_after else None
        by = parse_time(arrive_by) if arrive_by else None
        if (leave_after and after is None) or (arrive_by and by is None):
            return "Error: times must be HH:MM (24 h)."
        if parse_day(day) is None:
            return "Error: day must be a weekday name."
        rows = self.db.trains(departure, destination, day, after, by)
        return _found(rows, TRAIN_FIELDS)

    def book_train(self, train_id: str, people: int) -> str:
        """Book seats on a train by its train ID (e.g. TR7075). Returns a booking reference or
        an error."""
        row = self.db.train_by_id(train_id)
        if row is None:
            return f"Error: no train with ID '{train_id}'."
        n = _people(people)
        if n is None:
            return "Error: people must be 1-20."
        ref = booking_ref("train", {"train_id": row["trainID"], "people": n})
        return (
            f"Booked {n} seat(s) on {row['trainID']} ({norm(row['departure'])} {row['leaveAt']}"
            f" to {norm(row['destination'])} {row['arriveBy']}, {row['day']}). Reference: {ref}."
        )
