"""Summarise Langfuse v2 observation lists into per-sample enrichment scores. Pure."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from lab.domain.types import JSON

STAGE_NAMES = ("classify", "validate", "draft")


@dataclass(frozen=True)
class TraceSummary:
    complete: bool
    span_ms: dict[str, float] = field(default_factory=dict)
    generations: int = 0
    generations_prompt_linked: int = 0
    generations_with_usage: int = 0
    trace_cost_usd: float | None = None
    orphan_generations: int = 0  # generations when the app sample was not traced


def _as_mapping(obs: JSON) -> Mapping[str, Any]:
    return obs if isinstance(obs, Mapping) else {}


def _type(obs: Mapping[str, Any]) -> str:
    raw = obs.get("type") or obs.get("observationType") or ""
    return str(raw).upper()


def _name(obs: Mapping[str, Any]) -> str:
    return str(obs.get("name") or "")


def _latency_ms(obs: Mapping[str, Any]) -> float | None:
    if "latency" in obs and obs["latency"] is not None:
        # Langfuse public API: latency is seconds.
        try:
            return float(obs["latency"]) * 1000.0
        except (TypeError, ValueError):
            pass
    start, end = obs.get("startTime"), obs.get("endTime")
    if isinstance(start, str) and isinstance(end, str):
        try:
            s = datetime.fromisoformat(start.replace("Z", "+00:00"))
            e = datetime.fromisoformat(end.replace("Z", "+00:00"))
            return max(0.0, (e - s).total_seconds() * 1000.0)
        except ValueError:
            return None
    return None


def _has_usage(obs: Mapping[str, Any]) -> bool:
    for key in ("usage", "usageDetails", "usage_details"):
        usage = obs.get(key)
        if isinstance(usage, Mapping) and usage:
            return True
    return False


def _prompt_linked(obs: Mapping[str, Any]) -> bool:
    name = obs.get("promptName") or obs.get("prompt_name")
    version = obs.get("promptVersion") or obs.get("prompt_version")
    return bool(name) and version is not None


def _cost(obs: Mapping[str, Any]) -> float | None:
    for key in ("totalCost", "calculatedTotalCost", "total_cost"):
        value = obs.get(key)
        if isinstance(value, int | float) and not isinstance(value, bool):
            return float(value)
    details = obs.get("costDetails") or obs.get("cost_details")
    if isinstance(details, Mapping):
        total = details.get("total")
        if isinstance(total, int | float) and not isinstance(total, bool):
            return float(total)
    return None


def summarize_trace(observations: Sequence[JSON], *, traced: bool = True) -> TraceSummary:
    """Identify stage spans by name under any root; count generations and prompt links."""
    spans: dict[str, float] = {}
    generations = 0
    linked = 0
    with_usage = 0
    costs: list[float] = []
    orphan = 0

    for raw in observations:
        obs = _as_mapping(raw)
        kind = _type(obs)
        name = _name(obs)
        if name in STAGE_NAMES and (kind in {"SPAN", "EVENT"} or kind == ""):
            ms = _latency_ms(obs)
            if ms is not None:
                spans[name] = ms
        if kind == "GENERATION" or (kind == "" and name.startswith("generation")):
            generations += 1
            if _has_usage(obs):
                with_usage += 1
            if _prompt_linked(obs):
                linked += 1
            c = _cost(obs)
            if c is not None:
                costs.append(c)
            if not traced:
                orphan += 1

    complete = traced and all(s in spans for s in STAGE_NAMES) and with_usage >= 2
    return TraceSummary(
        complete=complete,
        span_ms=spans,
        generations=generations,
        generations_prompt_linked=linked,
        generations_with_usage=with_usage,
        trace_cost_usd=sum(costs) if costs else None,
        orphan_generations=orphan,
    )


def enrichment_scores(summary: TraceSummary) -> dict[str, float | bool | None]:
    """Per-sample scores merged into SampleRecord at export (EXT-16)."""
    return {
        "trace_complete": summary.complete,
        "span_ms_classify": summary.span_ms.get("classify"),
        "span_ms_validate": summary.span_ms.get("validate"),
        "span_ms_draft": summary.span_ms.get("draft"),
        "generations": float(summary.generations),
        "generations_prompt_linked": float(summary.generations_prompt_linked),
        "generations_with_usage": float(summary.generations_with_usage),
        "trace_cost_usd": summary.trace_cost_usd,
        "orphan_generations": float(summary.orphan_generations),
        # Lab LLM call count is filled by enrich.py (needs CallRecord).
        "lab_llm_calls": None,
    }
