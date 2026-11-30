"""The MultiWOZ venue and timetable databases, read-only, with MultiWOZ's value equivalences."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

type Row = dict[str, Any]

TABLES = ("restaurant", "hotel", "attraction", "train")
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")

# (field, written form) -> database form.
EQUIVALENT: dict[tuple[str, str], str] = {
    ("pricerange", "moderately priced"): "moderate",
    ("pricerange", "moderately"): "moderate",
    ("pricerange", "inexpensive"): "cheap",
    ("type", "guest house"): "guesthouse",
    ("type", "guest houses"): "guesthouse",
    ("type", "guesthouses"): "guesthouse",
    ("type", "hotels"): "hotel",
    ("type", "swimming pool"): "swimmingpool",
    ("type", "pool"): "swimmingpool",
    ("type", "concert hall"): "concerthall",
    ("type", "night club"): "nightclub",
    ("type", "multiple sports"): "mutliple sports",
    ("type", "sports"): "mutliple sports",
    ("type", "colleges"): "college",
    ("type", "museums"): "museum",
    ("type", "boats"): "boat",
    ("area", "center"): "centre",
    ("area", "city centre"): "centre",
    ("area", "city center"): "centre",
    ("parking", "free"): "yes",
    ("parking", "true"): "yes",
    ("parking", "false"): "no",
    ("internet", "free"): "yes",
    ("internet", "wifi"): "yes",
    ("internet", "true"): "yes",
    ("internet", "false"): "no",
}


def norm(text: object) -> str:
    """Lowercase, apostrophes dropped, `&` as `and`, whitespace collapsed."""
    s = str(text).lower().replace("\u2019", "").replace("'", "").replace("&", " and ")
    return " ".join(s.split())


def norm_value(field: str, value: object) -> str:
    v = norm(value)
    return EQUIVALENT.get((field, v), v)


def norm_name(name: object) -> str:
    n = re.sub(r"[^a-z0-9 ]+", " ", norm(name))
    n = " ".join(n.split())
    return n.removeprefix("the ") if n.count(" ") >= 2 else n


def _words_in(needle: str, haystack: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack) is not None


def names_match(query: object, name: object) -> bool:
    """Same venue: equal names, or one name contains the other as whole words
    ('meze bar restaurant' is 'meze bar')."""
    q, n = norm_name(query), norm_name(name)
    if not q or not n:
        return False
    return q == n or _words_in(q, n) or _words_in(n, q)


def parse_time(value: object) -> str | None:
    """`HH:MM` (24 h) or None."""
    m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(value))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return f"{h:02d}:{mi:02d}" if h < 24 and mi < 60 else None


def parse_day(value: object) -> str | None:
    d = norm(value)
    return d if d in WEEKDAYS else None


def parse_count(value: object) -> int | None:
    try:
        n = int(str(value).strip())
    except ValueError:
        return None
    return n if n > 0 else None


@dataclass(frozen=True)
class TravelDB:
    restaurant: tuple[Row, ...]
    hotel: tuple[Row, ...]
    attraction: tuple[Row, ...]
    train: tuple[Row, ...]

    @classmethod
    def from_tables(cls, tables: Mapping[str, Sequence[Row]]) -> TravelDB:
        return cls(**{t: tuple(tables[t]) for t in TABLES})

    @classmethod
    def load(cls, path: Path) -> TravelDB:
        return cls.from_tables(json.loads(path.read_text()))

    def table(self, domain: str) -> tuple[Row, ...]:
        rows: tuple[Row, ...] = getattr(self, domain)
        return rows

    def venues_named(self, domain: str, name: object) -> list[Row]:
        """Exact name first; otherwise every venue whose name matches by whole words."""
        rows = self.table(domain)
        exact = [r for r in rows if norm_name(r["name"]) == norm_name(name)]
        return exact or [r for r in rows if names_match(name, r["name"])]

    def venue(self, domain: str, name: object) -> Row | None:
        """The one venue with this name, or None when unknown or ambiguous."""
        found = self.venues_named(domain, name)
        return found[0] if len(found) == 1 else None

    def search(self, domain: str, filters: Mapping[str, object | None]) -> list[Row]:
        """Venues matching every given filter (name by whole words, the rest by equivalence)."""
        wanted = {k: v for k, v in filters.items() if v is not None and str(v).strip() != ""}
        out: list[Row] = []
        for row in self.table(domain):
            ok = True
            for field, value in wanted.items():
                if field == "name":
                    ok = names_match(value, row["name"])
                else:
                    ok = norm_value(field, value) == norm_value(field, row.get(field, ""))
                if not ok:
                    break
            if ok:
                out.append(row)
        return out

    def train_by_id(self, train_id: object) -> Row | None:
        tid = norm(train_id).upper()
        return next((r for r in self.train if r["trainID"] == tid), None)

    def trains(
        self,
        departure: object,
        destination: object,
        day: object,
        leave_after: str | None = None,
        arrive_by: str | None = None,
    ) -> list[Row]:
        """Trains on that route and day within the time window, by departure time."""
        rows = [
            r
            for r in self.train
            if norm(r["departure"]) == norm(departure)
            and norm(r["destination"]) == norm(destination)
            and norm(r["day"]) == norm(day)
            and (leave_after is None or r["leaveAt"] >= leave_after)
            and (arrive_by is None or r["arriveBy"] <= arrive_by)
        ]
        return sorted(rows, key=lambda r: (r["leaveAt"], r["trainID"]))


def tables_from_zip_members(read: Any) -> dict[str, list[Row]]:
    """The four tables from the MultiWOZ 2.1 archive; `read(name) -> bytes`."""
    return {t: json.loads(read(f"MultiWOZ_2.1/{t}_db.json")) for t in TABLES}
