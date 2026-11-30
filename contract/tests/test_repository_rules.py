"""Cross-file rules C2-C4, X3, X4: catalog and lesson files must agree."""

from __future__ import annotations

import json

from conftest import TODAY, minimal_lesson_data

from lesson_contract import Catalog, Issue, Lesson, canonical_json, is_canonical, repository_issues
from lesson_contract import issues as codes

LESSON_ID = "flight-search-extraction"
LESSON_FILE = f"{LESSON_ID}.json"


def build_lesson(*, placeholder: bool = False, title: str = "Flight search extraction") -> Lesson:
    data = minimal_lesson_data()
    data["provenance"]["placeholder"] = placeholder
    data["title"] = title
    return Lesson.model_validate(data, context={"today": TODAY})


def build_catalog(status: str = "ready", title: str = "Flight search extraction") -> Catalog:
    return Catalog.model_validate(
        {
            "schema_version": 1,
            "tracks": [
                {
                    "id": "foundations",
                    "title": "Foundations",
                    "summary": None,
                    "lessons": [
                        {"id": LESSON_ID, "title": title, "status": status},
                        {"id": "evals-in-ci", "title": "Evals in CI", "status": "coming_soon"},
                    ],
                }
            ],
        }
    )


def repo(
    catalog: Catalog,
    lessons: dict[str, Lesson],
    errors: dict[str, list[Issue]] | None = None,
    raw: dict[str, str] | None = None,
) -> list[tuple[str, str, str]]:
    files = {"catalog.json": canonical_json(catalog)}
    files |= {name: canonical_json(lesson) for name, lesson in lessons.items()}
    files |= {name: "{}" for name in (errors or {})}
    files |= raw or {}
    found = repository_issues(catalog, lessons, errors or {}, files)
    return [(i.file, i.code, i.path) for i in found]


def test_a_ready_lesson_with_measured_numbers_passes() -> None:
    assert repo(build_catalog("ready"), {LESSON_FILE: build_lesson()}) == []


def test_coming_soon_lessons_need_no_file() -> None:
    assert repo(build_catalog("coming_soon"), {}) == []


def test_a_coming_soon_lesson_may_ship_a_placeholder_preview() -> None:
    assert repo(build_catalog("coming_soon"), {LESSON_FILE: build_lesson(placeholder=True)}) == []


def test_a_ready_lesson_needs_its_file() -> None:
    assert repo(build_catalog("ready"), {}) == [
        ("catalog.json", codes.READY_LESSON_INVALID, "tracks[0].lessons[0].status")
    ]


def test_a_ready_lesson_cannot_ship_an_invalid_file() -> None:
    errors = {LESSON_FILE: [Issue(codes.INVALID_JSON, "", "bad")]}
    assert repo(build_catalog("ready"), {}, errors) == [
        ("catalog.json", codes.READY_LESSON_INVALID, "tracks[0].lessons[0].status")
    ]


def test_a_ready_lesson_cannot_ship_placeholder_numbers() -> None:
    found = repository_issues(
        build_catalog("ready"),
        {LESSON_FILE: build_lesson(placeholder=True)},
        {},
        {
            "catalog.json": canonical_json(build_catalog("ready")),
            LESSON_FILE: canonical_json(build_lesson(placeholder=True)),
        },
    )
    assert [(i.code, i.path) for i in found] == [
        (codes.READY_LESSON_INVALID, "tracks[0].lessons[0].status")
    ]
    assert "placeholder" in found[0].message


def test_catalog_and_lesson_titles_must_match() -> None:
    catalog = build_catalog("coming_soon", title="Flight search")
    assert repo(catalog, {LESSON_FILE: build_lesson()}) == [
        ("catalog.json", codes.CATALOG_TITLE_MISMATCH, "tracks[0].lessons[0].title")
    ]


def test_every_lesson_file_is_listed_in_the_catalog() -> None:
    stray = build_lesson()
    found = repo(build_catalog("coming_soon"), {"forgotten-lesson.json": stray})
    assert ("forgotten-lesson.json", codes.ORPHAN_LESSON_FILE, "") in found


def test_a_lesson_file_is_named_after_its_id() -> None:
    found = repo(build_catalog("coming_soon"), {"forgotten-lesson.json": build_lesson()})
    assert ("forgotten-lesson.json", codes.LESSON_ID_FILENAME_MISMATCH, "id") in found


def test_hand_edited_files_must_be_reformatted() -> None:
    lesson = build_lesson()
    reordered = json.dumps(json.loads(canonical_json(lesson)), indent=2, sort_keys=True) + "\n"
    found = repo(build_catalog("ready"), {LESSON_FILE: lesson}, raw={LESSON_FILE: reordered})
    assert found == [(LESSON_FILE, codes.NOT_CANONICAL, "")]


def test_a_dropped_null_key_is_not_canonical() -> None:
    lesson = build_lesson()
    data = json.loads(canonical_json(lesson))
    del data["provenance"]["notes"]
    edited = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    assert not is_canonical(edited, lesson)
    assert is_canonical(canonical_json(lesson), lesson)


def test_the_catalog_must_be_canonical_too() -> None:
    catalog = build_catalog("coming_soon")
    compact = json.dumps(json.loads(canonical_json(catalog)))
    assert repo(catalog, {}, raw={"catalog.json": compact}) == [
        ("catalog.json", codes.NOT_CANONICAL, "")
    ]
