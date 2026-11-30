"""The mock retail store: τ-bench's users, orders and products, one working copy per task."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

TABLES = ("users", "orders", "products")


@dataclass(frozen=True)
class StoreSnapshot:
    """The pristine store as JSON text; every task parses its own copy."""

    users: str
    orders: str
    products: str

    def fresh(self) -> RetailStore:
        return RetailStore(
            data={
                "users": json.loads(self.users),
                "orders": json.loads(self.orders),
                "products": json.loads(self.products),
            }
        )


@dataclass
class RetailStore:
    """A working copy. `applied` maps an idempotency key to the result its write returned, like
    a processed-requests table next to the data; it is not part of the store's hash."""

    data: dict[str, Any]
    applied: dict[str, str] = field(default_factory=dict)


def store_hash(data: dict[str, Any]) -> str:
    """τ-bench compares stores by a hash of their sorted, canonical content; this is the same
    equality over canonical JSON."""
    text = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()
