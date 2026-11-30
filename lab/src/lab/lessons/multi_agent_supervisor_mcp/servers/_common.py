"""Shared FastMCP/MCPServer bootstrap for the four domain servers.

The DB path is read from `MULTIWOZ_DB_PATH` (a JSON file with the four tables). Each server
registers the same callable methods the in-process agent uses, so names and results match.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from lab.lessons.multi_agent_supervisor_mcp.db import TravelDB
from lab.lessons.multi_agent_supervisor_mcp.tools import TOOLS_BY_DOMAIN, TravelTools

ENV_DB = "MULTIWOZ_DB_PATH"


def load_tools() -> TravelTools:
    path = os.environ.get(ENV_DB)
    if not path:
        raise SystemExit(f"{ENV_DB} is required")
    return TravelTools(TravelDB.load(Path(path)))


def build_server(domain: str) -> MCPServer:
    """An MCP server exposing `TOOLS_BY_DOMAIN[domain]` over stdio."""
    tools = load_tools()
    server = MCPServer(domain)
    for name in TOOLS_BY_DOMAIN[domain]:
        method: Callable[..., str] = tools.method(name)
        # Re-bind so MCPServer sees the method's name and docstring.
        server.add_tool(method, name=name, description=method.__doc__ or name)
    return server


def run_domain(domain: str) -> None:
    build_server(domain).run(transport="stdio")


def tool_signatures(domain: str) -> list[dict[str, Any]]:
    """Name + description for offline schema checks without spawning a process."""
    tools = TravelTools.__dict__
    out: list[dict[str, Any]] = []
    for name in TOOLS_BY_DOMAIN[domain]:
        fn = tools[name]
        out.append({"name": name, "description": (fn.__doc__ or "").strip()})
    return out
