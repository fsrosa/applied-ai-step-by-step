"""Lesson registry. `REGISTRY` holds published-track lessons and must stay a subset of
`lessons/catalog.json` (a test checks it); `EXAMPLES` holds framework examples."""

from __future__ import annotations

from typing import Any

from lab.lesson_api import LessonModule
from lab.lessons import (
    capstone_document_qa,
    chunking_ocr_ingestion,
    demo,
    evals_llm_judge_ci,
    langgraph_agent_hitl,
    multi_agent_supervisor_mcp,
    observability_langfuse,
    production_gateway,
    rag_hybrid_rerank,
    structured_outputs_tool_calling,
)

type AnyLesson = LessonModule[Any, Any, Any]

REGISTRY: dict[str, AnyLesson] = {
    structured_outputs_tool_calling.LESSON.id: structured_outputs_tool_calling.LESSON,
    rag_hybrid_rerank.LESSON.id: rag_hybrid_rerank.LESSON,
    chunking_ocr_ingestion.LESSON.id: chunking_ocr_ingestion.LESSON,
    evals_llm_judge_ci.LESSON.id: evals_llm_judge_ci.LESSON,
    observability_langfuse.LESSON.id: observability_langfuse.LESSON,
    langgraph_agent_hitl.LESSON.id: langgraph_agent_hitl.LESSON,
    multi_agent_supervisor_mcp.LESSON.id: multi_agent_supervisor_mcp.LESSON,
    production_gateway.LESSON.id: production_gateway.LESSON,
    capstone_document_qa.LESSON.id: capstone_document_qa.LESSON,
}

EXAMPLES: dict[str, AnyLesson] = {demo.LESSON.id: demo.LESSON}


class UnknownLessonError(KeyError):
    pass


def resolve(lesson_id: str) -> AnyLesson:
    lesson = REGISTRY.get(lesson_id) or EXAMPLES.get(lesson_id)
    if lesson is None:
        known = ", ".join(sorted(REGISTRY | EXAMPLES)) or "none"
        raise UnknownLessonError(f"unknown lesson '{lesson_id}' (registered: {known})")
    return lesson


def is_example(lesson_id: str) -> bool:
    return lesson_id in EXAMPLES and lesson_id not in REGISTRY
