"""`lab publish` / `lab unpublish`: flip a catalog entry with contract validation (spec §6.8)."""

from __future__ import annotations

import datetime as dt

from lesson_contract.models import LessonStatus

from lab.domain import issues as codes
from lab.domain.catalog_ops import set_status
from lab.domain.issues import LabIssue
from lab.ports import ContractIO


def publish_lesson(
    lesson_id: str, status: LessonStatus, io: ContractIO, today: dt.date
) -> list[LabIssue]:
    """Returns blocking issues; on any failure the catalog keeps its previous bytes."""
    if status == "ready":
        try:
            lesson = io.read_lesson(lesson_id)
        except ValueError as exc:
            return [LabIssue(codes.CONTRACT_INVALID, f"{lesson_id}.json does not validate: {exc}")]
        if lesson is None:
            return [
                LabIssue(
                    codes.LESSON_FILE_MISSING, f"{lesson_id}.json does not exist; export it first"
                )
            ]
        if lesson.provenance.placeholder:
            return [
                LabIssue(
                    codes.PLACEHOLDER_LESSON,
                    f"{lesson_id} has placeholder numbers; run it live and export it first",
                )
            ]
    catalog = io.read_catalog()
    updated, found = set_status(catalog, lesson_id, status)
    if updated is None:
        return found
    previous = io.read_bytes("catalog.json")
    io.write_catalog(updated)
    errors = [i for i in io.validate(today) if i.is_error]
    if errors:
        io.write_bytes("catalog.json", previous)
        return [LabIssue(codes.CONTRACT_INVALID, i.render()) for i in errors]
    return []
