"""Lesson registry. `REGISTRY` holds published-track lessons and must stay a subset of
`lessons/catalog.json` (a test checks it); `EXAMPLES` holds framework examples."""

from __future__ import annotations

from typing import Any

from lab.lesson_api import LessonModule
from lab.lessons import demo

type AnyLesson = LessonModule[Any, Any, Any]

REGISTRY: dict[str, AnyLesson] = {}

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
