"""Lesson `multi-agent-supervisor-mcp`: supervisor + MCP on MultiWOZ travel goals."""

from __future__ import annotations

from lab.lesson_api import LessonModule, Slice
from lab.lessons.multi_agent_supervisor_mcp.dataset import INFO, MultiWozSource
from lab.lessons.multi_agent_supervisor_mcp.goals import ONE_DOMAIN, TWO_DOMAIN, TravelGoal
from lab.lessons.multi_agent_supervisor_mcp.metrics import METRICS
from lab.lessons.multi_agent_supervisor_mcp.narrative import CLAIMS, LESSON_ID, build_lesson
from lab.lessons.multi_agent_supervisor_mcp.resources import TravelResources, lifespan, prepare
from lab.lessons.multi_agent_supervisor_mcp.scoring import TravelOutput, score
from lab.lessons.multi_agent_supervisor_mcp.variants import VARIANTS, fake_responder

NOTES = (
    "Goal messages are rewritten from second to first person with a fixed regex table.",
    "Bookings are stateless (deterministic references); scoring reads them from the tool trace.",
    "MCP sessions stay open for the whole run (persistent ClientSession per domain).",
    "Costs at OpenCode Go list prices.",
    "MCP tools load via ClientSession (mcp 2.3 MCPServer; adapters 0.3 still import the removed"
    " fastmcp path).",
)

SLICES = (
    Slice(id="single_mcp_one", parent="single_mcp", strata=frozenset({ONE_DOMAIN})),
    Slice(id="supervisor_one", parent="supervisor", strata=frozenset({ONE_DOMAIN})),
    Slice(id="single_mcp_multi", parent="single_mcp", strata=frozenset({TWO_DOMAIN})),
    Slice(id="supervisor_multi", parent="supervisor", strata=frozenset({TWO_DOMAIN})),
    Slice(id="routed_one", parent="routed", strata=frozenset({ONE_DOMAIN})),
    Slice(id="routed_multi", parent="routed", strata=frozenset({TWO_DOMAIN})),
)

LESSON: LessonModule[TravelGoal, TravelOutput, TravelResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator"}),
    dataset=MultiWozSource(),
    default_sample=24,
    sample_seed=707,
    stratify=True,
    variants=VARIANTS,
    slices=SLICES,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    prepare_version="1",
    lifespan=lifespan,
    notes=NOTES,
    fake_responder=fake_responder,
)

__all__ = ["INFO", "LESSON", "LESSON_ID"]
