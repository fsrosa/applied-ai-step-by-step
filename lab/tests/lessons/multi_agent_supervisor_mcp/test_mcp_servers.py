"""MCP stdio servers: schemas match in-process tools; sessions stay open."""

from __future__ import annotations

import json
import os

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lab.lessons.multi_agent_supervisor_mcp.lc_tools import inprocess_tools
from lab.lessons.multi_agent_supervisor_mcp.mcp_tools import load_session_tools
from lab.lessons.multi_agent_supervisor_mcp.servers import DOMAINS, SERVER_MODULE
from lab.lessons.multi_agent_supervisor_mcp.servers._common import ENV_DB
from tests.lessons.multi_agent_supervisor_mcp.fixtures import DB_PATH, tools


def _normalize(schema: dict) -> dict:
    """Drop titles/defaults so MCP and LangChain schemas compare on types and names."""

    def clean(node: object) -> object:
        if isinstance(node, dict):
            return {
                k: clean(v)
                for k, v in node.items()
                if k not in {"title", "default", "additionalProperties"}
            }
        if isinstance(node, list):
            return [clean(x) for x in node]
        return node

    return clean(schema)  # type: ignore[return-value]


@pytest.mark.asyncio
async def test_mcp_tool_schemas_equal_inprocess_schemas() -> None:
    inproc = {
        convert_to_openai_tool(t)["function"]["name"]: convert_to_openai_tool(t)["function"]
        for t in inprocess_tools(tools())
    }
    env = {**os.environ, ENV_DB: str(DB_PATH)}
    for domain in DOMAINS:
        params = StdioServerParameters(
            command=os.environ.get("UV_PYTHON", "python"),
            args=["-m", SERVER_MODULE[domain]],
            env=env,
        )
        # Prefer the same interpreter that runs pytest (uv run).
        import sys

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", SERVER_MODULE[domain]],
            env=env,
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            mcp_tools = await load_session_tools(session)
            assert {t.name for t in mcp_tools}
            for tool in mcp_tools:
                mcp_fn = convert_to_openai_tool(tool)["function"]
                assert tool.name in inproc, tool.name
                assert mcp_fn["name"] == inproc[tool.name]["name"]
                mcp_desc = " ".join((mcp_fn.get("description") or "").split())
                in_desc = " ".join((inproc[tool.name].get("description") or "").split())
                assert mcp_desc.split(".")[0] == in_desc.split(".")[0]
                assert _normalize(mcp_fn["parameters"]) == _normalize(
                    inproc[tool.name]["parameters"]
                )


@pytest.mark.asyncio
async def test_persistent_session_reused_for_many_calls() -> None:
    import sys

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", SERVER_MODULE["attraction"]],
        env={**os.environ, ENV_DB: str(DB_PATH)},
    )
    async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools_lc = await load_session_tools(session)
        find = next(t for t in tools_lc if t.name == "find_attractions")
        for _ in range(20):
            raw = await find.ainvoke({"area": "north", "type": "boat"})
            data = json.loads(raw)
            assert "results" in data
