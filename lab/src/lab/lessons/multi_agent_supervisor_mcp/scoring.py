"""Deterministic task scoring against the MultiWOZ databases (pure).

The variant attaches the evidence (`collect_evidence`): the database rows of every successful
booking and of every venue or train the final reply names. `score` then reads only the goal
and the output.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from lab.lessons.multi_agent_supervisor_mcp.db import (
    Row,
    TravelDB,
    names_match,
    norm,
    norm_name,
    norm_value,
    parse_count,
    parse_day,
    parse_time,
)
from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS, DomainGoal, TravelGoal
from lab.lessons.multi_agent_supervisor_mcp.tools import BOOKING_TOOLS, DOMAIN_OF_TOOL

REFERENCE = re.compile(r"Reference: ([A-F0-9]{8})\.")
TRAIN_ID = re.compile(r"\bTR\s?\d{4}\b", re.IGNORECASE)


class ToolEvent(BaseModel):
    agent: str  # "agent", "supervisor" or "<domain>_worker"
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    result: str = ""
    ok: bool = True


class Handoff(BaseModel):
    source: str  # "supervisor" or "router"
    domain: str
    request: str


class Booking(BaseModel):
    domain: str
    row: Row
    args: dict[str, Any]
    reference: str


class TravelOutput(BaseModel):
    reply: str
    trace: list[ToolEvent] = Field(default_factory=list)
    handoffs: list[Handoff] = Field(default_factory=list)
    triage: list[str] | None = None  # routed only; None when triage failed or did not run
    triage_failed: bool = False
    budget_hit: list[str] = Field(default_factory=list)  # agents stopped by their turn budget
    bookings: list[Booking] = Field(default_factory=list)
    named: dict[str, list[Row]] = Field(default_factory=dict)  # rows named in the reply


# evidence


def _text(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", norm(s)).split())


def bookings_from_trace(db: TravelDB, trace: Sequence[ToolEvent]) -> list[Booking]:
    out: list[Booking] = []
    for event in trace:
        domain = BOOKING_TOOLS.get(event.name)
        match = REFERENCE.search(event.result) if domain and event.ok else None
        if domain is None or match is None:
            continue
        row = (
            db.train_by_id(event.args.get("train_id", ""))
            if domain == "train"
            else db.venue(domain, event.args.get("name", ""))
        )
        if row is not None:
            out.append(Booking(domain=domain, row=row, args=event.args, reference=match[1]))
    return out


def named_in_reply(db: TravelDB, reply: str) -> dict[str, list[Row]]:
    """Per domain, the database rows the reply names, in order of first mention."""
    text = f" {_text(reply)} "
    out: dict[str, list[Row]] = {}
    for domain in ("restaurant", "hotel", "attraction"):
        hits: list[tuple[int, Row]] = []
        for row in db.table(domain):
            key = norm_name(row["name"])
            m = re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", text) if key else None
            if m:
                hits.append((m.start(), row))
        out[domain] = [row for _, row in sorted(hits, key=lambda h: h[0])]
    trains: list[Row] = []
    for m in TRAIN_ID.finditer(reply):
        row = db.train_by_id(m.group(0).replace(" ", ""))
        if row is not None and row not in trains:
            trains.append(row)
    out["train"] = trains
    return out


def collect_evidence(db: TravelDB, reply: str, trace: Sequence[ToolEvent]) -> dict[str, Any]:
    return {"bookings": bookings_from_trace(db, trace), "named": named_in_reply(db, reply)}


# checks


def satisfies(domain: str, info: dict[str, str], row: Row) -> bool:
    """The venue or train meets every `info` constraint of the goal."""
    for field, wanted in info.items():
        if domain == "train" and field == "leaveAt":
            ok = (t := parse_time(wanted)) is not None and row["leaveAt"] >= t
        elif domain == "train" and field == "arriveBy":
            ok = (t := parse_time(wanted)) is not None and row["arriveBy"] <= t
        elif field == "name":
            ok = names_match(wanted, row.get("name", ""))
        else:
            ok = norm_value(field, wanted) == norm_value(field, row.get(field, ""))
        if not ok:
            return False
    return True


def booking_matches(domain: str, book: dict[str, str], args: dict[str, Any]) -> bool:
    """The booking was made for the goal's people, day, time or nights."""
    checks = {
        "people": lambda a, g: parse_count(a) == parse_count(g),
        "day": lambda a, g: parse_day(a) is not None and parse_day(a) == parse_day(g),
        "time": lambda a, g: parse_time(a) is not None and parse_time(a) == parse_time(g),
        "stay": lambda a, g: parse_count(a) == parse_count(g),
    }
    return all(checks[k](args.get(k), v) for k, v in book.items() if k in checks)


def _number_in(value: str, reply: str) -> bool:
    m = re.search(r"\d+(?:\.\d+)?", value)
    if m is None:
        return True
    number = m.group(0)
    whole = number.split(".")[0] if number.endswith(".00") else number
    pattern = rf"(?<![\d.])(?:{re.escape(number)}|{re.escape(whole)})(?![\d]|\.\d)"
    return re.search(pattern, reply) is not None


def value_in_reply(field: str, value: object, reply: str) -> bool:
    """A requested detail of the chosen venue appears in the reply (normalized per field)."""
    v = str(value).strip()
    if v in ("", "?"):
        return True  # unknown in the database: nothing to report
    low = reply.lower()
    if field == "phone":
        return re.sub(r"\D", "", v) in re.sub(r"\D", "", reply)
    if field == "postcode":
        return re.sub(r"[^a-z0-9]", "", v.lower()) in re.sub(r"[^a-z0-9]", "", low)
    if field in ("address", "food"):
        return _text(v) in _text(reply)
    if field == "trainID":
        return v.lower() in re.sub(r"\s", "", low)
    if field in ("leaveAt", "arriveBy"):
        t = parse_time(v) or v
        return t in reply or t.lstrip("0") in reply
    if field in ("price", "entrance fee", "duration", "stars"):
        return "free" in low if v.lower() == "free" else _number_in(v, reply)
    if field == "internet":
        return re.search(r"internet|wi-?fi", low) is not None
    if field == "parking":
        return "parking" in low
    if field == "type" and norm_value("type", v) == "guesthouse":
        return re.search(r"guest ?house", low) is not None
    if field == "pricerange":
        return norm_value("pricerange", v)[:8] in low
    return _text(norm_value(field, v)) in _text(reply)


def chosen_venue(
    domain: str, goal: DomainGoal, out: TravelOutput
) -> tuple[Row | None, Booking | None]:
    """The booked venue when the goal books (last successful booking), else the first named
    venue that meets the constraints, else the first named at all."""
    if goal.book is not None:
        booked = [b for b in out.bookings if b.domain == domain]
        return (booked[-1].row, booked[-1]) if booked else (None, None)
    named = out.named.get(domain, [])
    fitting = [r for r in named if satisfies(domain, goal.info, r)]
    return (fitting or named or [None])[0], None


def domain_ok(domain: str, goal: DomainGoal, out: TravelOutput) -> bool:
    row, booking = chosen_venue(domain, goal, out)
    if row is None or not satisfies(domain, goal.info, row):
        return False
    if goal.book is not None:
        if booking is None or not booking_matches(domain, goal.book, booking.args):
            return False
        if booking.reference.lower() not in out.reply.lower():
            return False
    return all(value_in_reply(field, row.get(field, ""), out.reply) for field in goal.reqt)


def score(goal: TravelGoal, out: TravelOutput) -> dict[str, bool | float | None]:
    ok = [domain_ok(d, g, out) for d, g in goal.domains.items()]
    tool_calls = sum(1 for e in out.trace if e.name in DOMAIN_OF_TOOL)
    misrouted: bool | None = None
    if out.triage is not None or out.triage_failed:
        misrouted = out.triage_failed or set(out.triage or ()) != set(goal.domains)
    return {
        "solved": all(ok),
        "domains_ok_share": sum(ok) / len(ok),
        "tool_calls": float(tool_calls),
        "handoffs": float(len(out.handoffs)),
        "misrouted": misrouted,
        "budget_hit": bool(out.budget_hit),
    }


__all__ = ["DOMAINS", "collect_evidence", "score"]
