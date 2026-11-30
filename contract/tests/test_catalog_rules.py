"""Catalog rule C1 and the shipped v1 catalog."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_DIR
from pydantic import ValidationError

from lesson_contract import Catalog, ContractViolation
from lesson_contract import issues as codes
from lesson_contract.rules import canonical_json, is_canonical


def catalog_data() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "tracks": [
            {
                "id": "foundations",
                "title": "Foundations",
                "summary": None,
                "lessons": [
                    {"id": "structured-outputs", "title": "Structured outputs", "status": "ready"},
                    {"id": "evals", "title": "Evals in CI", "status": "coming_soon"},
                ],
            },
            {
                "id": "retrieval",
                "title": "Retrieval",
                "summary": "Context.",
                "lessons": [
                    {"id": "rag-hybrid", "title": "Hybrid RAG", "status": "coming_soon"},
                ],
            },
        ],
    }


def catalog_violations(data: dict[str, Any]) -> list[tuple[str, str]]:
    try:
        Catalog.model_validate(data)
    except ValidationError as err:
        cause = err.errors()[0]["ctx"]["error"]
        assert isinstance(cause, ContractViolation)
        return [(i.code, i.path) for i in cause.issues]
    return []


def test_a_catalog_with_unique_tracks_and_lessons_is_accepted() -> None:
    assert catalog_violations(catalog_data()) == []


def test_two_tracks_cannot_share_an_id() -> None:
    data = catalog_data()
    data["tracks"][1]["id"] = "foundations"
    assert catalog_violations(data) == [(codes.DUPLICATE_CATALOG_ID, "tracks[1].id")]


def test_a_lesson_is_listed_only_once_across_all_tracks() -> None:
    data = catalog_data()
    data["tracks"][1]["lessons"][0]["id"] = "evals"
    assert catalog_violations(data) == [(codes.DUPLICATE_CATALOG_ID, "tracks[1].lessons[0].id")]


def test_a_track_needs_at_least_one_lesson() -> None:
    data = catalog_data()
    data["tracks"][1]["lessons"] = []
    with pytest.raises(ValidationError):
        Catalog.model_validate(data)


def test_publishing_a_lesson_writes_the_catalog_in_canonical_form() -> None:
    text = (REPO_DIR / "lessons" / "catalog.json").read_text(encoding="utf-8")
    catalog = Catalog.model_validate_json(text)
    # Flip a coming_soon entry so the test stays valid as lessons go ready.
    track_i, lesson_i, entry = next(
        (ti, li, lesson)
        for ti, track in enumerate(catalog.tracks)
        for li, lesson in enumerate(track.lessons)
        if lesson.status == "coming_soon"
    )
    track = catalog.tracks[track_i]
    lessons = list(track.lessons)
    lessons[lesson_i] = entry.model_copy(update={"status": "ready"})
    published_track = track.model_copy(update={"lessons": lessons})
    tracks = list(catalog.tracks)
    tracks[track_i] = published_track
    published = Catalog.model_validate({"schema_version": 1, "tracks": tracks})

    written = canonical_json(published)

    assert written.endswith("}\n")
    assert '      "lessons": [\n' in written
    assert is_canonical(written, Catalog.model_validate_json(written))
    assert Catalog.model_validate_json(written).tracks[track_i].lessons[lesson_i].status == "ready"
    # Round-trip: flipping that one entry back must restore the on-disk catalog.
    restored_lessons = list(published.tracks[track_i].lessons)
    restored_lessons[lesson_i] = entry
    restored_track = published.tracks[track_i].model_copy(update={"lessons": restored_lessons})
    restored_tracks = list(published.tracks)
    restored_tracks[track_i] = restored_track
    restored = Catalog.model_validate({"schema_version": 1, "tracks": restored_tracks})
    assert canonical_json(restored) == text


def test_a_catalog_entry_may_carry_a_one_line_summary_up_to_240_characters() -> None:
    data = catalog_data()
    data["tracks"][0]["lessons"][0]["summary"] = "x" * 240
    assert Catalog.model_validate(data).tracks[0].lessons[0].summary == "x" * 240

    data["tracks"][0]["lessons"][0]["summary"] = "x" * 241
    with pytest.raises(ValidationError):
        Catalog.model_validate(data)


def test_an_entry_without_a_summary_is_written_with_an_explicit_null() -> None:
    catalog = Catalog.model_validate(catalog_data())
    assert catalog.tracks[1].lessons[0].summary is None
    assert '"summary": null,\n          "status"' in canonical_json(catalog)


def test_every_v1_catalog_entry_has_a_summary_sentence() -> None:
    catalog = Catalog.model_validate_json(
        (REPO_DIR / "lessons" / "catalog.json").read_text(encoding="utf-8")
    )
    for entry in (e for track in catalog.tracks for e in track.lessons):
        assert entry.summary and entry.summary.endswith("."), entry.id


def test_the_v1_catalog_lists_nine_lessons_in_four_tracks() -> None:
    text = (REPO_DIR / "lessons" / "catalog.json").read_text(encoding="utf-8")
    catalog = Catalog.model_validate_json(text)
    entries = [entry for track in catalog.tracks for entry in track.lessons]

    assert [t.id for t in catalog.tracks] == ["foundations", "retrieval", "agents", "production"]
    assert len(entries) == 9
    assert {entry.status for entry in entries} <= {"coming_soon", "ready"}
    for entry in entries:
        if entry.status == "ready":
            assert (REPO_DIR / "lessons" / f"{entry.id}.json").is_file(), entry.id
    assert canonical_json(catalog) == text
