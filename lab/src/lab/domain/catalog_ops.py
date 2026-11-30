"""Catalog status changes."""

from __future__ import annotations

from lesson_contract import Catalog
from lesson_contract.models import LessonStatus

from lab.domain import issues as codes
from lab.domain.issues import LabIssue


def set_status(
    catalog: Catalog, lesson_id: str, status: LessonStatus
) -> tuple[Catalog | None, list[LabIssue]]:
    if not any(e.id == lesson_id for t in catalog.tracks for e in t.lessons):
        return None, [LabIssue(codes.UNKNOWN_LESSON, f"'{lesson_id}' is not in the catalog")]
    data = catalog.model_dump(mode="json")
    for track in data["tracks"]:
        for entry in track["lessons"]:
            if entry["id"] == lesson_id:
                entry["status"] = status
    return Catalog.model_validate(data), []
