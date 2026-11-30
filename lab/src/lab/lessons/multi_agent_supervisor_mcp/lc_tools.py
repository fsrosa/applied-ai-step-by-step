"""Build LangChain tools from `TravelTools` so schemas match what MCP servers expose."""

from __future__ import annotations

import inspect
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.tools import StructuredTool

from lab.lessons.multi_agent_supervisor_mcp.goals import DOMAINS
from lab.lessons.multi_agent_supervisor_mcp.mcp_tools import wrap_recording
from lab.lessons.multi_agent_supervisor_mcp.tools import TOOLS_BY_DOMAIN, TravelTools


def _structured(name: str, method: Callable[..., str]) -> StructuredTool:
    return StructuredTool.from_function(
        method,
        name=name,
        description=(inspect.getdoc(method) or name).strip(),
    )


def inprocess_tools(
    travel: TravelTools,
    domains: Sequence[str] = DOMAINS,
    *,
    agent: str = "agent",
    on_event: Callable[..., None] | None = None,
) -> list[StructuredTool]:
    """The ten (or fewer) domain tools as LangChain tools, optionally recording each call."""
    tools: list[StructuredTool] = []
    for domain in domains:
        for name in TOOLS_BY_DOMAIN[domain]:
            tool = _structured(name, travel.method(name))
            if on_event is not None:
                tool = wrap_recording(tool, agent=agent, on_event=on_event)
            tools.append(tool)
    return tools


def openai_tool_schemas(
    travel: TravelTools, domains: Sequence[str] = DOMAINS
) -> list[dict[str, Any]]:
    """`convert_to_openai_tool` payloads for schema-equality tests."""
    from langchain_core.utils.function_calling import convert_to_openai_tool

    return [convert_to_openai_tool(t) for t in inprocess_tools(travel, domains)]
