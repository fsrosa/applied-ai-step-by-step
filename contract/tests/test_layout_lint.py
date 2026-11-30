"""Layout lint: warnings point at diagrams that will read badly but never block a lesson."""

from __future__ import annotations

import pytest
from conftest import FIXTURE_PATH, TODAY, Data, Violations

from lesson_contract import Issue, Lesson, lesson_issues
from lesson_contract import issues as codes
from lesson_contract.rules import _segment_crosses_cell


def _with_link(data: Data, source: str, target: str) -> Data:
    data["steps"][0]["scene"]["links"].append(
        {
            "id": f"{source}-{target}",
            "source": source,
            "target": target,
            "label": None,
            "style": "dashed",
            "arrow": "end",
        }
    )
    return data


def test_a_link_through_a_third_entity_is_a_warning_not_an_error(
    lesson_data: Data, violations: Violations
) -> None:
    data = _with_link(lesson_data, "user", "llm")

    assert violations(data) == []
    lesson = Lesson.model_validate(data, context={"today": TODAY})
    assert lesson_issues(lesson, TODAY) == [
        Issue(
            codes.LINK_CROSSES_ENTITY,
            "steps[0].scene.links[2]",
            "link 'user-llm' passes through entity 'app' at (1, 0)",
            severity="warning",
        )
    ]


def test_a_warning_renders_with_its_severity() -> None:
    issue = Issue(codes.LINK_CROSSES_ENTITY, "steps[0].scene.links[2]", "m", "a.json", "warning")
    assert issue.render() == "a.json: warning: link_crosses_entity at steps[0].scene.links[2]: m"
    assert not issue.is_error
    assert Issue(codes.RAW_HTML, "p", "m").is_error


@pytest.mark.parametrize(
    ("a", "b", "cell", "crosses"),
    [
        ((0, 0), (2, 0), (1, 0), True),
        ((0, 0), (0, 3), (0, 2), True),
        ((0, 0), (2, 2), (1, 1), True),
        ((0, 0), (2, 1), (1, 0), True),
        ((0, 0), (2, 1), (1, 1), True),
        ((0, 0), (1, 1), (1, 0), False),
        ((0, 0), (1, 1), (0, 1), False),
        ((0, 0), (2, 0), (1, 1), False),
        ((0, 0), (2, 0), (3, 0), False),
        ((0, 0), (3, 1), (1, 1), False),
        ((0, 0), (3, 1), (2, 1), True),
    ],
)
def test_segment_between_cell_centres_crosses_only_cells_whose_interior_it_enters(
    a: tuple[int, int], b: tuple[int, int], cell: tuple[int, int], crosses: bool
) -> None:
    assert _segment_crosses_cell(a, b, cell) is crosses
    assert _segment_crosses_cell(b, a, cell) is crosses


def test_the_example_lesson_has_no_layout_warnings() -> None:
    lesson = Lesson.model_validate_json(
        FIXTURE_PATH.read_text(encoding="utf-8"), context={"today": TODAY}
    )
    assert lesson_issues(lesson, TODAY) == []
