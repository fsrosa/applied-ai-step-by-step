"""Lesson `langgraph-agent-hitl`: LangGraph agent with human-in-the-loop."""

from __future__ import annotations

from lab.lesson_api import LessonModule
from lab.lessons.langgraph_agent_hitl import fake
from lab.lessons.langgraph_agent_hitl.dataset import INFO, SOURCE, RetailTask
from lab.lessons.langgraph_agent_hitl.metrics import METRICS
from lab.lessons.langgraph_agent_hitl.narrative import CLAIMS, LESSON_ID, TITLE, build_lesson
from lab.lessons.langgraph_agent_hitl.resources import HitlResources, lifespan, prepare
from lab.lessons.langgraph_agent_hitl.scoring import HitlOutput, score
from lab.lessons.langgraph_agent_hitl.variants import VARIANTS

NOTES = (
    "Single-shot adaptation of τ-bench retail: the user message is the task instruction; there is"
    " no LLM user simulator. Numbers are not comparable to the τ-bench leaderboard. The reviewer"
    " is scripted from each task's expected actions (an upper bound on a real reviewer). Costs are"
    " at OpenCode Go list prices. Sample n=12 by default (Wilson intervals ~±25 pp on rates)."
)


LESSON: LessonModule[RetailTask, HitlOutput, HitlResources] = LessonModule(
    id=LESSON_ID,
    roles=frozenset({"generator"}),
    dataset=SOURCE,
    default_sample=12,
    sample_seed=606,
    stratify=True,
    variants=VARIANTS,
    score=score,
    metrics=METRICS,
    build_lesson=build_lesson,
    claims=CLAIMS,
    prepare=prepare,
    lifespan=lifespan,
    notes=(NOTES,),
    fake_responder=fake.respond,
)

__all__ = ["INFO", "LESSON", "LESSON_ID", "TITLE"]
