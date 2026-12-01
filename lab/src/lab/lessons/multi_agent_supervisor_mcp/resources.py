"""Prepare the MultiWOZ DBs and open four persistent MCP sessions for the run."""

from __future__ import annotations

import json
import sys
import tempfile
from collections.abc import AsyncIterator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from langchain_core.tools import StructuredTool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lab.adapters.clock import VirtualClock
from lab.lessons.multi_agent_supervisor_mcp.dataset import (
    INFO,
    TRAIN_DB_URL,
    ZIP_URL,
    load_goals_and_db,
)
from lab.lessons.multi_agent_supervisor_mcp.db import TravelDB
from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS, TravelGoal
from lab.lessons.multi_agent_supervisor_mcp.lc_tools import inprocess_tools
from lab.lessons.multi_agent_supervisor_mcp.mcp_tools import load_session_tools
from lab.lessons.multi_agent_supervisor_mcp.servers import SERVER_MODULE
from lab.lessons.multi_agent_supervisor_mcp.servers._common import ENV_DB
from lab.lessons.multi_agent_supervisor_mcp.tools import TravelTools
from lab.orchestration.context import PrepareContext


@dataclass
class TravelResources:
    """Shared by every variant for one run."""

    db: TravelDB
    travel: TravelTools
    db_path: Path
    inprocess: dict[str, list[StructuredTool]] = field(default_factory=dict)
    mcp: dict[str, list[StructuredTool]] = field(default_factory=dict)
    sessions: dict[str, ClientSession] = field(default_factory=dict)


def _write_tables(db: TravelDB, path: Path) -> None:
    payload = {
        "restaurant": list(db.restaurant),
        "hotel": list(db.hotel),
        "attraction": list(db.attraction),
        "train": list(db.train),
    }
    path.write_text(json.dumps(payload))


async def prepare(pctx: PrepareContext, samples: Sequence[TravelGoal]) -> TravelResources:
    """Load the four tables from the locked MultiWOZ files and cache them for MCP servers."""
    del samples
    cached = pctx.artifacts.path("multiwoz_tables.json")
    if cached.exists():
        db = TravelDB.load(cached)
    else:
        zip_bytes = (await pctx.files.file(INFO, ZIP_URL)).read_bytes()
        if zip_bytes[:2] != b"PK":
            raise ValueError("MultiWOZ zip is not an archive (Git LFS pointer?)")
        train_rows = json.loads((await pctx.files.file(INFO, TRAIN_DB_URL)).read_text())
        _, db = load_goals_and_db(zip_bytes, train_rows)
        _write_tables(db, cached)
    db_path = pctx.artifacts.path("multiwoz_db.json")
    if not db_path.exists():
        _write_tables(db, db_path)
    travel = TravelTools(db)
    return TravelResources(
        db=db,
        travel=travel,
        db_path=db_path,
        inprocess={d: inprocess_tools(travel, [d]) for d in DOMAINS},
    )


@asynccontextmanager
async def lifespan(
    pctx: PrepareContext, prepared: TravelResources
) -> AsyncIterator[TravelResources]:
    """Open one stdio ClientSession per domain for the whole run; close them on exit. On a
    virtual clock (fake and replay runs) each call's real stdio round trip is charged to it."""
    import os

    clock = pctx.clock if pctx is not None else None
    on_round_trip = clock.advance if isinstance(clock, VirtualClock) else None

    stack = AsyncExitStack()
    await stack.__aenter__()
    try:
        for domain in DOMAINS:
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", SERVER_MODULE[domain]],
                env={**os.environ, ENV_DB: str(prepared.db_path)},
            )
            read, write = await stack.enter_async_context(stdio_client(params))
            session = await stack.enter_async_context(ClientSession(read, write))
            await session.initialize()
            prepared.sessions[domain] = session
            prepared.mcp[domain] = await load_session_tools(session, on_round_trip=on_round_trip)
        yield prepared
    finally:
        await stack.__aexit__(None, None, None)
        prepared.sessions.clear()
        prepared.mcp.clear()


@asynccontextmanager
async def test_resources(db: TravelDB) -> AsyncIterator[TravelResources]:
    """Prepare + lifespan over a temporary DB file (unit/integration tests)."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        db_path = root / "multiwoz_db.json"
        _write_tables(db, db_path)
        travel = TravelTools(db)
        prepared = TravelResources(
            db=db,
            travel=travel,
            db_path=db_path,
            inprocess={d: inprocess_tools(travel, [d]) for d in DOMAINS},
        )
        async with lifespan(None, prepared):  # type: ignore[arg-type]
            yield prepared


def materialise_from_db(db: TravelDB, directory: Path) -> Path:
    path = directory / "multiwoz_tables.json"
    directory.mkdir(parents=True, exist_ok=True)
    _write_tables(db, path)
    return path
