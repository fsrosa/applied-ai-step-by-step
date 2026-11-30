"""Runs only with `pytest -m pg --allow-hosts=127.0.0.1,localhost` and a reachable PGVECTOR_URL."""

from __future__ import annotations

import os

import pytest

from lab.adapters.pgvector_store import PgVectorStore, table_name
from lab.ports import VectorItem


def test_table_names_are_sanitized() -> None:
    assert table_name("rag-hybrid/v1") == "lab_rag_hybrid_v1"


@pytest.fixture
def url() -> str:
    value = os.environ.get("PGVECTOR_URL")
    if not value:
        pytest.skip("PGVECTOR_URL not set")
    return value


@pytest.mark.pg
async def test_upsert_and_search(url: str) -> None:
    store = PgVectorStore(url, "pytest-store", dimensions=3)
    try:
        await store.upsert(
            [
                VectorItem("a", [1.0, 0.0, 0.0], "alpha", {"doc": "x"}),
                VectorItem("b", [0.0, 1.0, 0.0], "beta", {"doc": "y"}),
            ]
        )
        hits = await store.search([0.9, 0.1, 0.0], k=2)
        assert [h.id for h in hits] == ["a", "b"]
        filtered = await store.search([0.9, 0.1, 0.0], k=2, where={"doc": "y"})
        assert [h.id for h in filtered] == ["b"]
    finally:
        await store.drop()
