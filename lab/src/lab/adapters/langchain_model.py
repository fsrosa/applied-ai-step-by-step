"""LangChain chat model over the metered gateway, so LangChain, LangGraph and Ragas calls are
timed, priced, traced, cached and replayable like direct calls."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler, AsyncCallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.output_parsers import JsonOutputParser, PydanticOutputParser
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableMap, RunnablePassthrough
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, ConfigDict, Field

from lab.domain.types import JSON, Message, ToolCall, ToolSpec
from lab.domain.types import ChatResult as GatewayResult
from lab.orchestration.context import TOOL_STAGE

if TYPE_CHECKING:
    from lab.orchestration.context import RunContext, ToolMeter


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part if isinstance(part, str) else str(part.get("text", ""))
            for part in content
            if isinstance(part, str | dict)
        )
    return str(content)


def to_gateway_messages(messages: Sequence[BaseMessage]) -> list[Message]:
    out: list[Message] = []
    for m in messages:
        if isinstance(m, SystemMessage):
            out.append(Message(role="system", content=_text(m.content)))
        elif isinstance(m, HumanMessage):
            out.append(Message(role="user", content=_text(m.content)))
        elif isinstance(m, AIMessage):
            calls = tuple(
                ToolCall(
                    id=tc.get("id") or f"call_{i}",
                    name=tc["name"],
                    arguments=json.dumps(tc["args"]),
                )
                for i, tc in enumerate(m.tool_calls)
            )
            out.append(
                Message(role="assistant", content=_text(m.content) or None, tool_calls=calls)
            )
        elif isinstance(m, ToolMessage):
            out.append(Message(role="tool", content=_text(m.content), tool_call_id=m.tool_call_id))
        else:
            raise TypeError(f"unsupported message type: {type(m).__name__}")
    return out


def to_ai_message(result: GatewayResult) -> AIMessage:
    tool_calls: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    for tc in result.tool_calls:
        try:
            args = json.loads(tc.arguments or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments are not an object")
            tool_calls.append({"name": tc.name, "args": args, "id": tc.id, "type": "tool_call"})
        except ValueError as exc:
            invalid.append(
                {
                    "name": tc.name,
                    "args": tc.arguments,
                    "id": tc.id,
                    "error": str(exc),
                    "type": "invalid_tool_call",
                }
            )
    usage = result.usage
    return AIMessage(
        content=result.content or "",
        tool_calls=tool_calls,
        invalid_tool_calls=invalid,
        usage_metadata={
            "input_tokens": usage.prompt_tokens,
            "output_tokens": usage.completion_tokens,
            "total_tokens": usage.total_tokens,
        },
        response_metadata={
            "model_name": result.upstream_model,
            "finish_reason": result.finish_reason,
        },
    )


def _tool_spec(tool: dict[str, Any]) -> ToolSpec:
    fn = tool["function"]
    return ToolSpec(
        name=fn["name"], description=fn.get("description", ""), parameters=fn["parameters"]
    )


class GatewayChatModel(BaseChatModel):
    """`ctx.chat_model(role)`. Supports `bind_tools` and `with_structured_output(method=
    "json_schema" | "function_calling" | "json_mode")`. Async only (`ainvoke`)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    context: Any  # RunContext (Any: pydantic cannot validate the class)
    role: str = "generator"
    temperature: float | None = None
    max_tokens: int | None = None
    proxy: dict[str, Any] = Field(default_factory=dict)
    expect: bool = False

    @property
    def _llm_type(self) -> str:
        return "lab-gateway"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError("GatewayChatModel is async only; use ainvoke/astream")

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        ctx: RunContext = self.context
        tools = tuple(_tool_spec(t) for t in kwargs.get("tools", ()))
        req = ctx.request(
            self.role,
            to_gateway_messages(messages),
            tools=tools,
            tool_choice=kwargs.get("tool_choice"),
            response_format=kwargs.get("response_format"),
            temperature=self.temperature,
            max_tokens=self.max_tokens,
            proxy=kwargs.get("proxy", self.proxy),
            expect=self.expect,
        )
        result = await ctx.llm.complete(req)
        return ChatResult(generations=[ChatGeneration(message=to_ai_message(result))])

    def bind_tools(
        self,
        tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool],
        *,
        tool_choice: str | None = None,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, AIMessage]:
        formatted = [convert_to_openai_tool(t) for t in tools]
        choice = {"any": "required"}.get(tool_choice or "", tool_choice)
        if choice and choice not in ("auto", "none", "required"):
            choice = json.dumps({"type": "function", "function": {"name": choice}})
        return self.bind(tools=formatted, tool_choice=choice, **kwargs)

    def with_structured_output(
        self,
        schema: dict[str, Any] | type,
        *,
        include_raw: bool = False,
        method: Literal["json_schema", "function_calling", "json_mode"] = "json_schema",
        strict: bool = True,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, dict[str, Any] | BaseModel]:
        if method == "function_calling":
            return super().with_structured_output(schema, include_raw=include_raw)
        parser: Runnable[Any, Any]
        if isinstance(schema, type) and issubclass(schema, BaseModel):
            parser = PydanticOutputParser(pydantic_object=schema)
        else:
            parser = JsonOutputParser()
        if method == "json_mode":
            response_format: JSON = {"type": "json_object"}
        else:
            fn = convert_to_openai_tool(schema)["function"]
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": fn["name"], "schema": fn["parameters"], "strict": strict},
            }
        llm = self.bind(response_format=response_format)
        if not include_raw:
            return llm | parser
        assign = RunnablePassthrough.assign(
            parsed=lambda x: parser.invoke(x["raw"]), parsing_error=lambda _: None
        )
        fallback = RunnablePassthrough.assign(parsed=lambda _: None)
        return RunnableMap(raw=llm) | assign.with_fallbacks(
            [fallback], exception_key="parsing_error"
        )


class ToolMeteringCallback(AsyncCallbackHandler):
    """Counts LangChain/LangGraph tool executions into the sample's `tool_calls` and times each
    as stage `metadata["lab_stage"]` (default `tool`). Nested runs are their own occurrences."""

    def __init__(self, meter: ToolMeter) -> None:
        self._meter = meter
        self._open: dict[UUID, tuple[str, tuple[float, float]]] = {}

    async def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        stage = str((metadata or {}).get("lab_stage", TOOL_STAGE))
        self._open[run_id] = (stage, self._meter.start(str((serialized or {}).get("name", "tool"))))

    async def on_tool_end(self, output: Any, *, run_id: UUID, **kwargs: Any) -> None:
        self._close(run_id)

    async def on_tool_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._close(run_id)

    def _close(self, run_id: UUID) -> None:
        opened = self._open.pop(run_id, None)
        if opened is not None:
            self._meter.finish(opened[1], opened[0])
