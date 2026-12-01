"""Load MCP tools into LangChain tools from a persistent ClientSession.

`langchain-mcp-adapters` 0.3 imports the removed `mcp.server.fastmcp` path under mcp 2.3, so
this lesson uses the ClientSession protocol directly. Behaviour matches `load_mcp_tools(session)`:
one session, reused for every call.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from langchain_core.tools import StructuredTool
from mcp import ClientSession
from pydantic import Field, create_model


def _json_type(schema: dict[str, Any]) -> Any:
    """Map a JSON Schema type (including anyOf nullables) to a Python annotation."""
    if "anyOf" in schema:
        non_null = [s for s in schema["anyOf"] if s.get("type") != "null"]
        inner = _json_type(non_null[0]) if non_null else Any
        return inner | None
    kind = schema.get("type")
    return {
        "string": str,
        "integer": int,
        "number": float,
        "boolean": bool,
        "array": list,
        "object": dict,
    }.get(kind, Any)


def _args_model(name: str, input_schema: dict[str, Any]) -> type:
    props = input_schema.get("properties") or {}
    required = set(input_schema.get("required") or [])
    fields: dict[str, Any] = {}
    for key, prop in props.items():
        annotation = _json_type(prop)
        default = ... if key in required else prop.get("default", None)
        fields[key] = (annotation, Field(default=default, description=prop.get("description")))
    return create_model(f"{name}Args", **fields)


def _result_text(result: Any) -> str:
    if getattr(result, "isError", False):
        parts = []
        for block in result.content or []:
            text = getattr(block, "text", None)
            parts.append(text if text is not None else str(block))
        return "Error: " + " ".join(parts)
    texts: list[str] = []
    for block in result.content or []:
        text = getattr(block, "text", None)
        if text is not None:
            texts.append(text)
    if texts:
        return "\n".join(texts)
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        if isinstance(structured, dict) and set(structured) == {"result"}:
            value = structured["result"]
            return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        return json.dumps(structured, ensure_ascii=False)
    return ""


async def load_session_tools(
    session: ClientSession, *, on_round_trip: Callable[[float], None] | None = None
) -> list[StructuredTool]:
    """LangChain tools that call `session.call_tool` (same session for every invocation).
    `on_round_trip` receives each call's wall time in ms."""
    listed = await session.list_tools()
    tools: list[StructuredTool] = []
    for mcp_tool in listed.tools:
        raw_schema = getattr(mcp_tool, "input_schema", None) or getattr(
            mcp_tool, "inputSchema", None
        )
        schema = dict(raw_schema or {"type": "object", "properties": {}})
        args_model = _args_model(mcp_tool.name, schema)

        async def _arun(
            _tool_name: str = mcp_tool.name,
            **kwargs: Any,
        ) -> str:
            started = time.perf_counter()
            result = await session.call_tool(_tool_name, arguments=kwargs)
            if on_round_trip is not None:
                on_round_trip((time.perf_counter() - started) * 1000)
            return _result_text(result)

        def _run(**kwargs: Any) -> str:
            raise NotImplementedError("MCP tools are async-only in this lesson")

        tools.append(
            StructuredTool(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_model,
                coroutine=_arun,
                func=_run,
            )
        )
    return tools


def wrap_recording(
    tool: StructuredTool,
    *,
    agent: str,
    on_event: Callable[..., None],
) -> StructuredTool:
    """Record each successful/failed call as a scoring ToolEvent while preserving schemas."""

    async def _arun(**kwargs: Any) -> str:
        try:
            result = await tool.ainvoke(kwargs)
            text = result if isinstance(result, str) else str(result)
        except Exception as exc:
            text = f"Error: {exc}"
        on_event(
            agent=agent,
            name=tool.name,
            args=dict(kwargs),
            result=text,
            ok=not text.startswith("Error:"),
        )
        return text

    def _run(**kwargs: Any) -> str:
        raise NotImplementedError("recording wrappers are async-only")

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
        coroutine=_arun,
        func=_run,
        metadata=dict(tool.metadata or {}),
    )
