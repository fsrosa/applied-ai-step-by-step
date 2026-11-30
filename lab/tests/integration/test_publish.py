"""Scenario 12 and the placeholder rule of scenario 11."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from lesson_contract import Catalog, Issue, canonical_json

from lab.adapters.contract_io import FsContractIO
from lab.domain import issues as codes
from lab.orchestration.export import export_lesson
from lab.orchestration.publish import publish_lesson
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, fake_responder

TODAY = dt.date(2026, 11, 30)


async def _exported(tmp_path: Path, mode: str) -> harness.Harness:
    h = harness.make(tmp_path, mode=mode, responder=fake_responder)  # type: ignore[arg-type]
    await run_lesson(LESSON, RunOptions(), h.deps)
    assert export_lesson(LESSON, h.deps, h.io).ok
    return h


def _status(io: FsContractIO) -> str:
    return io.read_catalog().tracks[0].lessons[0].status


async def test_publishing_real_data_marks_the_lesson_ready_canonically(tmp_path: Path) -> None:
    h = await _exported(tmp_path, "live")
    assert publish_lesson("toy-lesson", "ready", h.io, TODAY) == []
    assert _status(h.io) == "ready"
    text = (tmp_path / "lessons" / "catalog.json").read_text()
    assert text == canonical_json(Catalog.model_validate_json(text))
    assert [i for i in h.io.validate(TODAY) if i.is_error] == []


async def test_unpublishing_sets_coming_soon(tmp_path: Path) -> None:
    h = await _exported(tmp_path, "live")
    publish_lesson("toy-lesson", "ready", h.io, TODAY)
    assert publish_lesson("toy-lesson", "coming_soon", h.io, TODAY) == []
    assert _status(h.io) == "coming_soon"


async def test_publishing_a_placeholder_is_refused(tmp_path: Path) -> None:
    h = await _exported(tmp_path, "fake")
    [issue] = publish_lesson("toy-lesson", "ready", h.io, TODAY)
    assert issue.code == codes.PLACEHOLDER_LESSON
    assert _status(h.io) == "coming_soon"


async def test_publishing_without_an_exported_file_is_refused(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    [issue] = publish_lesson("toy-lesson", "ready", h.io, TODAY)
    assert issue.code == codes.LESSON_FILE_MISSING


class FailingIO(FsContractIO):
    def validate(self, today: dt.date) -> list[Issue]:
        return [Issue("ready_lesson_invalid", "", "simulated failure", file="catalog.json")]


async def test_a_failed_check_restores_the_previous_catalog(tmp_path: Path) -> None:
    await _exported(tmp_path, "live")
    io = FailingIO(tmp_path / "lessons")
    before = (tmp_path / "lessons" / "catalog.json").read_bytes()
    [issue] = publish_lesson("toy-lesson", "ready", io, TODAY)
    assert issue.code == codes.CONTRACT_INVALID
    assert (tmp_path / "lessons" / "catalog.json").read_bytes() == before
