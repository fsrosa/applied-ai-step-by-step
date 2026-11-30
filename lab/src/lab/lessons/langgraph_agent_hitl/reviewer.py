"""The scripted reviewer: approves a proposed write only if the customer asked for it.

It plays the customer, who knows what they asked for, so it approves a write iff one of the
task's expected writes has the same tool and equal normalized arguments. That makes it an upper
bound on a real reviewer, and it makes wrong writes impossible by construction for gated runs.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from lab.lessons.langgraph_agent_hitl.dataset import Action

REJECTION = "Not approved: this is not what the customer asked for."
APPROVAL = "Approved."

# Tools whose item lists pair up position by position (old item i becomes new item i).
PAIRED_ITEMS = frozenset({"exchange_delivered_order_items", "modify_pending_order_items"})


@dataclass(frozen=True)
class Decision:
    approved: bool
    reason: str


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    if isinstance(value, list | tuple):
        return tuple(sorted(Counter(_freeze(v) for v in value).items(), key=repr))
    return value


def normalize_args(name: str, args: Mapping[str, Any]) -> Any:
    """Strings and ids compare exactly; lists compare as multisets; paired item lists compare
    as a multiset of (old, new) pairs."""
    rest = dict(args)
    pairs: Any = None
    if name in PAIRED_ITEMS:
        old, new = rest.pop("item_ids", None), rest.pop("new_item_ids", None)
        if isinstance(old, list) and isinstance(new, list) and len(old) == len(new):
            counted = Counter((_freeze(o), _freeze(n)) for o, n in zip(old, new, strict=True))
            pairs = tuple(sorted(counted.items(), key=repr))
        else:
            pairs = ("unpaired", _freeze(old), _freeze(new))
    return (name, pairs, _freeze(rest))


def matches_expected(name: str, args: Mapping[str, Any], expected: Sequence[Action]) -> bool:
    key = normalize_args(name, args)
    return any(normalize_args(a.name, a.kwargs) == key for a in expected)


def decide(pending: Mapping[str, Any], expected: Sequence[Action]) -> Decision:
    """`pending` is the interrupt payload: `{"tool": name, "args": {...}}`."""
    if matches_expected(str(pending["tool"]), pending.get("args") or {}, expected):
        return Decision(True, APPROVAL)
    return Decision(False, REJECTION)
