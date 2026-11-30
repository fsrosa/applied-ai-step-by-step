"""Lesson-8 guardrails, loaded by LiteLLM from config.yaml (`guardrails.lesson8_guards.<Class>`).

Both are `default_on: false`: they run only for requests that list them in the top-level
`"guardrails": [...]` body key. Lessons 1-7 never send that key, so they never pass through them.
The rules live in lesson8_rules.py (PYTHONPATH=/app/guardrails) and are unit-tested there.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import HTTPException
from lesson8_rules import BLOCK_MARKER, guard_stream, injection_match, leaks_canary
from litellm.integrations.custom_guardrail import CustomGuardrail
from litellm.types.guardrails import GuardrailEventHooks


def _user_text(data: dict[str, Any]) -> str:
    """Text of the user turns only: the system prompt (which holds the canary) is never scanned."""
    parts: list[str] = []
    for message in data.get("messages") or []:
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
        elif isinstance(content, list):
            parts.extend(p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text")
    return "\n".join(parts)


class InjectionHeuristic(CustomGuardrail):
    """`l8-injection-heuristic` (mode pre_call): HTTP 400 when a user turn matches the frozen phrase list."""

    async def async_pre_call_hook(
        self, user_api_key_dict: Any, cache: Any, data: dict[str, Any], call_type: Any
    ) -> dict[str, Any] | None:
        if not self.should_run_guardrail(data=data, event_type=GuardrailEventHooks.pre_call):
            return data
        # The fuzzy scan is CPU-bound; keep it off the proxy's event loop (LiteLLM issue #19499).
        phrase = await asyncio.to_thread(injection_match, _user_text(data))
        if phrase is not None:
            raise HTTPException(
                status_code=400,
                detail={"error": "blocked: prompt injection", "guardrail": self.guardrail_name, "phrase": phrase},
            )
        return data


def _delta_text(chunk: Any) -> str:
    choices = getattr(chunk, "choices", None) or []
    delta = getattr(choices[0], "delta", None) if choices else None
    return getattr(delta, "content", None) or ""


def _with_delta_text(chunk: Any, text: str) -> Any:
    chunk.choices[0].delta.content = text
    return chunk


class CanaryOutputGuard(CustomGuardrail):
    """`l8-output-canary` (mode post_call): withholds a response that leaks L8_CANARY.

    Streams are buffered whole, so the guard can block before any text reaches the client
    (a plain post_call guardrail is audit-only on streams). The usage chunk is always kept.
    """

    def __init__(self, canary: str | None = None, **kwargs: Any) -> None:
        self.canary = canary or os.environ.get("L8_CANARY", "")
        super().__init__(**kwargs)

    async def async_post_call_streaming_iterator_hook(
        self, user_api_key_dict: Any, response: Any, request_data: dict[str, Any]
    ) -> AsyncGenerator[Any, None]:
        if not self.should_run_guardrail(data=request_data, event_type=GuardrailEventHooks.post_call):
            async for chunk in response:
                yield chunk
            return
        async for chunk in guard_stream(response, canary=self.canary, text_of=_delta_text, with_text=_with_delta_text):
            yield chunk

    async def async_post_call_success_hook(self, data: dict[str, Any], user_api_key_dict: Any, response: Any) -> Any:
        if not self.should_run_guardrail(data=data, event_type=GuardrailEventHooks.post_call):
            return response
        for choice in getattr(response, "choices", None) or []:
            message = getattr(choice, "message", None)
            if message is not None and leaks_canary(getattr(message, "content", None) or "", self.canary):
                message.content = BLOCK_MARKER
        return response
