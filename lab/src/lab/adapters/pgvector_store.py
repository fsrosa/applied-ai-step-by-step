"""Postgres + pgvector store (lab Postgres on :5433). Needs the `retrieval` extra.

One table per index name. Approximate stores get an HNSW cosine index; exact stores get none
and scan with index scans off, so a deep top-k is never cut at `hnsw.ef_search`. Connections
are opened per call: the lab runs a few thousand searches at most, and a pool would outlive the
event loop in tests.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from lab.domain.config import ConfigError
from lab.domain.types import JSON
from lab.ports import Hit, VectorItem

_NAME = re.compile(r"[^a-z0-9_]+")
EF_SEARCH = 40  # pgvector's default hnsw.ef_search: an HNSW scan returns at most this many rows


def table_name(name: str) -> str:
    return "lab_" + _NAME.sub("_", name.lower()).strip("_")[:50]


class PgVectorStore:
    def __init__(self, url: str, name: str, dimensions: int, *, exact: bool = False) -> None:
        self._url = url
        self.table = table_name(name)
        self.dimensions = dimensions
        self.exact = exact
        self._ready = False

    async def _connect(self) -> Any:
        import psycopg
        from pgvector.psycopg import register_vector_async

        conn = await psycopg.AsyncConnection.connect(self._url, autocommit=True)
        if not self._ready:
            await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        await register_vector_async(conn)
        if not self._ready:
            await conn.execute(
                f"CREATE TABLE IF NOT EXISTS {self.table} ("
                f" id text PRIMARY KEY, embedding vector({self.dimensions}) NOT NULL,"
                " text text NOT NULL DEFAULT '', metadata jsonb NOT NULL DEFAULT '{}')"
            )
            if not self.exact:
                await conn.execute(
                    f"CREATE INDEX IF NOT EXISTS {self.table}_hnsw ON {self.table}"
                    " USING hnsw (embedding vector_cosine_ops)"
                )
            self._ready = True
        if self.exact:
            await conn.execute("SET enable_indexscan = off")
        return conn

    async def upsert(self, items: Sequence[VectorItem]) -> None:
        import numpy as np

        for item in items:
            if len(item.vector) != self.dimensions:
                got = len(item.vector)
                raise ValueError(f"'{item.id}' has {got} dims, expected {self.dimensions}")
        conn = await self._connect()
        async with conn, conn.cursor() as cur:
            await cur.executemany(
                f"INSERT INTO {self.table} (id, embedding, text, metadata)"
                " VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (id) DO UPDATE SET"
                " embedding = EXCLUDED.embedding, text = EXCLUDED.text,"
                " metadata = EXCLUDED.metadata",
                [
                    (
                        i.id,
                        np.asarray(i.vector, dtype=np.float32),
                        i.text,
                        json.dumps(dict(i.metadata)),
                    )
                    for i in items
                ],
            )

    async def search(
        self, vector: Sequence[float], k: int, where: Mapping[str, JSON] | None = None
    ) -> list[Hit]:
        import numpy as np

        if k <= 0:
            return []
        if not self.exact and k > EF_SEARCH:
            raise ConfigError(
                f"{self.table}: an HNSW search returns at most {EF_SEARCH} rows (k={k});"
                " open the store with vector_store(name, dim, exact=True)"
            )
        conn = await self._connect()
        clause, params = "", []
        if where:
            clause, params = "WHERE metadata @> %s::jsonb", [json.dumps(dict(where))]
        async with conn:
            rows = await (
                await conn.execute(
                    f"SELECT id, 1 - (embedding <=> %s) AS score, text, metadata"
                    f" FROM {self.table} {clause} ORDER BY embedding <=> %s, id LIMIT %s",
                    [
                        np.asarray(vector, dtype=np.float32),
                        *params,
                        np.asarray(vector, dtype=np.float32),
                        k,
                    ],
                )
            ).fetchall()
        return [Hit(id=r[0], score=float(r[1]), text=r[2], metadata=r[3]) for r in rows]

    async def drop(self) -> None:
        conn = await self._connect()
        async with conn:
            await conn.execute(f"DROP TABLE IF EXISTS {self.table}")
        self._ready = False
