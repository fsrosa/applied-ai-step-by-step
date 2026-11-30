"""Runs only with `pytest -m pg --allow-hosts=127.0.0.1,localhost` and a reachable PGVECTOR_URL."""

from __future__ import annotations

import os

import pytest

from lab.adapters.memory_store import InMemoryVectorStore
from lab.adapters.pgvector_store import EF_SEARCH, PgVectorStore, table_name
from lab.domain.config import ConfigError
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


async def test_filtered_exact_search_returns_only_matching_rows() -> None:
    store = InMemoryVectorStore(2)
    await store.upsert(
        [VectorItem(f"d{i}", [1.0, i / 100], f"t{i}", {"paper": i % 3}) for i in range(150)]
    )
    hits = await store.search([1.0, 0.0], k=100, where={"paper": 1})
    assert len(hits) == 50 and {h.metadata["paper"] for h in hits} == {1}


async def test_approximate_pg_store_refuses_k_beyond_ef_search() -> None:
    store = PgVectorStore("postgresql://unused", "pytest-ann", dimensions=2)
    with pytest.raises(ConfigError, match="exact=True"):
        await store.search([1.0, 0.0], k=EF_SEARCH + 1)


@pytest.mark.pg
async def test_exact_store_returns_k_rows_beyond_ef_search(url: str) -> None:
    store = PgVectorStore(url, "pytest-exact", dimensions=2, exact=True)
    try:
        await store.upsert(
            [VectorItem(f"d{i:03}", [1.0, i / 100], "", {"paper": i % 2}) for i in range(150)]
        )
        assert len(await store.search([1.0, 0.0], k=100)) == 100
        filtered = await store.search([1.0, 0.0], k=100, where={"paper": 1})
        assert len(filtered) == 75 and {h.metadata["paper"] for h in filtered} == {1}
    finally:
        await store.drop()


@pytest.mark.pg
async def test_memory_and_pg_exact_results_agree(url: str) -> None:
    items = [
        VectorItem(f"d{i:03}", [1.0, (i * 37 % 101) / 50, i / 150], "", {}) for i in range(120)
    ]
    pg = PgVectorStore(url, "pytest-agree", dimensions=3, exact=True)
    memory = InMemoryVectorStore(3)
    try:
        await pg.upsert(items)
        await memory.upsert(items)
        query = [0.4, 1.0, 0.2]
        got = [h.id for h in await pg.search(query, k=60)]
        assert got == [h.id for h in await memory.search(query, k=60)]
    finally:
        await pg.drop()
