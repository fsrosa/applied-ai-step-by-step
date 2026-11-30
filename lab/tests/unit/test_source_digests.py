"""EXT-20: LessonModule.source_paths folded into variant digests."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from lab.lesson_api import lesson_source_files, source_digest
from tests.toy_lesson import LESSON


def test_lesson_package_files_are_included_by_default(tmp_path: Path) -> None:
    files = lesson_source_files(LESSON, repo_root=tmp_path)
    assert files
    assert any("toy_lesson" in str(p) for p in files)
    assert files[0].is_dir()
    digest_with = source_digest(LESSON.variants[0], extra_files=files)
    digest_bare = source_digest(LESSON.variants[0], extra_files=())
    assert digest_with != digest_bare


def test_editing_a_listed_source_file_marks_runs_stale(tmp_path: Path) -> None:
    helper = tmp_path / "infra" / "guard.py"
    helper.parent.mkdir(parents=True)
    helper.write_text("VERSION = 1\n")
    lesson = dataclasses.replace(LESSON, source_paths=("infra/guard.py",))
    files = lesson_source_files(lesson, repo_root=tmp_path)
    before = source_digest(lesson.variants[0], extra_files=files)
    helper.write_text("VERSION = 2\n")
    after = source_digest(lesson.variants[0], extra_files=files)
    assert before != after


def test_files_outside_the_package_count_only_when_listed(tmp_path: Path) -> None:
    outside = tmp_path / "other.py"
    outside.write_text("x = 1\n")
    bare_files = lesson_source_files(LESSON, repo_root=tmp_path)
    bare = source_digest(LESSON.variants[0], extra_files=bare_files)
    listed = dataclasses.replace(LESSON, source_paths=("other.py",))
    with_listed = source_digest(
        listed.variants[0],
        extra_files=lesson_source_files(listed, repo_root=tmp_path),
    )
    assert bare != with_listed
