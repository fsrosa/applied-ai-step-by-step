"""Pipeline output model."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class TriageOutput(BaseModel):
    model_config = ConfigDict(frozen=True)

    intent: str | None
    intent_correct: bool
    reply: str | None
    trace_id: str | None = None
    sampled: bool | None = None
    error: str | None = None
    reasoning: str | None = None
    classifier_raw: str | None = None
