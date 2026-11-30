"""Variant output, stored in every `SampleRecord`. Semantic failures are data, never raised."""

from __future__ import annotations

from pydantic import BaseModel, Field

from lab.lessons.structured_outputs_tool_calling.validation import Call


class Attempt(BaseModel):
    raw: str  # the content, or `name(arguments)` for a tool call
    parse_error: str | None = None
    violations: list[str] = Field(default_factory=list)  # validator messages


class CallOutput(BaseModel):
    attempts: list[Attempt]
    call: Call | None  # parsed call of the final attempt
    question: str | None = None  # sample question (for scene payloads)
    tools: list[str] | None = None  # bound tool names (tool variants)
    shortlist: list[str] | None = None  # tools picked by the shortlist (tool_shortlist_6)
    answer: str | None = None  # final text after the stub tool result
    json_schema_accepted: bool | None = None  # strict_validated only

    @property
    def final(self) -> Attempt:
        return self.attempts[-1]
