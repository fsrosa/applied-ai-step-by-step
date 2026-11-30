"""Prepare the store + wiki; lifespan opens the checkpointer pool for the run."""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from lab.lesson_api import PrepareContext
from lab.lessons.langgraph_agent_hitl.dataset import (
    DATA_ORDERS,
    DATA_PRODUCTS,
    DATA_USERS,
    INFO,
    WIKI,
    RetailTask,
)
from lab.lessons.langgraph_agent_hitl.store import StoreSnapshot

CHECKPOINT_SCHEMA = "lg_hitl"


@dataclass
class HitlResources:
    snapshot: StoreSnapshot
    wiki: str
    checkpointer: object | None = None  # AsyncPostgresSaver | InMemorySaver | AsyncSqliteSaver


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


async def prepare(pctx: PrepareContext, samples: Sequence[RetailTask]) -> HitlResources:
    """Load the store JSON and wiki through `pctx.files`. Independent of the selection."""
    del samples  # prepare must not depend on which tasks were sampled
    users = _read(await pctx.files.file(INFO, DATA_USERS))
    orders = _read(await pctx.files.file(INFO, DATA_ORDERS))
    products = _read(await pctx.files.file(INFO, DATA_PRODUCTS))
    wiki = _read(await pctx.files.file(INFO, WIKI))
    return HitlResources(
        snapshot=StoreSnapshot(users=users, orders=orders, products=products), wiki=wiki
    )


@asynccontextmanager
async def lifespan(pctx: PrepareContext, prepared: HitlResources) -> AsyncIterator[HitlResources]:
    """Open an AsyncPostgresSaver when live; InMemorySaver for fake/replay."""
    if pctx.postgres_url is None:
        from langgraph.checkpoint.memory import InMemorySaver

        yield HitlResources(
            snapshot=prepared.snapshot, wiki=prepared.wiki, checkpointer=InMemorySaver()
        )
        return

    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    # Lesson-owned schema so cache prune can drop only these tables.
    url = prepared_url(pctx.postgres_url)
    async with AsyncPostgresSaver.from_conn_string(url) as saver:
        await saver.setup()
        yield HitlResources(snapshot=prepared.snapshot, wiki=prepared.wiki, checkpointer=saver)


def prepared_url(postgres_url: str) -> str:
    """Append search_path=lg_hitl without dropping existing query params."""
    sep = "&" if "?" in postgres_url else "?"
    if "search_path" in postgres_url:
        return postgres_url
    return f"{postgres_url}{sep}options=-c%20search_path%3D{CHECKPOINT_SCHEMA}"
