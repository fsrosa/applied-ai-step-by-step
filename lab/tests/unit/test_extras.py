"""EXT-21: `make lab-check` installs every optional extra the lessons import."""

from __future__ import annotations

import importlib.util
from importlib.metadata import version

import pytest

EXTRAS = {
    "core": ["pyarrow"],
    "retrieval": ["psycopg", "pgvector", "rank_bm25"],
    "eval": ["ragas", "deepeval"],
    "agents": [
        "langchain",
        "langgraph",
        "langgraph.checkpoint.postgres",
        "langgraph.checkpoint.sqlite",
        "psycopg_pool",
        "mcp",
        "langchain_mcp_adapters",
    ],
    "docs": ["pypdf", "rapidfuzz"],
}


@pytest.mark.parametrize(
    "module", [m for modules in EXTRAS.values() for m in modules], ids=lambda m: m
)
def test_every_extra_is_installed(module: str) -> None:
    assert importlib.util.find_spec(module) is not None


def test_pinned_eval_and_agent_versions() -> None:
    assert version("deepeval") == "4.3.6"
    assert version("ragas") == "0.4.4"
    assert version("langgraph").startswith("1.2.")
    assert version("mcp").startswith("2.3.")
    assert version("langchain-mcp-adapters").startswith("0.3.")
