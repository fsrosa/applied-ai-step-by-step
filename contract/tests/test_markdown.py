"""Inline Markdown reads the same in the lab, the contract check and the site (spec §2.7)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from conftest import CONTRACT_DIR, TODAY, Data, Violations

from lesson_contract import Lesson
from lesson_contract import issues as codes
from lesson_contract.markdown import Token, parse_inline

VECTORS: list[dict[str, Any]] = json.loads(
    (CONTRACT_DIR / "fixtures" / "markdown-vectors.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("vector", VECTORS, ids=[v["case"] for v in VECTORS])
def test_text_tokenizes_exactly_like_the_golden_vectors(vector: dict[str, Any]) -> None:
    assert [t.to_json() for t in parse_inline(vector["input"])] == vector["tokens"]


def test_golden_vectors_cover_every_token_type() -> None:
    types = {t["type"] for v in VECTORS for t in v["tokens"]}
    assert types == {"text", "code", "strong", "em", "link"}
    assert all(set(v) == {"case", "input", "tokens"} for v in VECTORS)


def test_tokens_never_nest_and_adjacent_text_is_merged() -> None:
    tokens = parse_inline("a \\* b **c** d")
    assert tokens == [Token("text", "a * b "), Token("strong", "c"), Token("text", " d")]


def test_only_links_carry_an_href() -> None:
    tokens = parse_inline("[x](https://example.com) y")
    assert [t.to_json() for t in tokens] == [
        {"type": "link", "text": "x", "href": "https://example.com"},
        {"type": "text", "text": " y"},
    ]


def test_every_markdown_field_in_the_example_lesson_parses(fixture_text: str) -> None:
    lesson = Lesson.model_validate_json(fixture_text, context={"today": TODAY})
    first = parse_inline(lesson.steps[0].body[0])
    assert ("em", '"Cheapest flight from Lisbon to Berlin on Friday?"') in [
        (t.type, t.text) for t in first
    ]
    assert ("code", "search_flights(origin, destination, date)") in [
        (t.type, t.text) for t in first
    ]


def test_html_inside_a_code_span_is_code_not_raw_html(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["body"] = ["Returns `List<Flight>` or `<none>`."]
    assert violations(lesson_data) == []


def test_html_next_to_a_code_span_is_still_rejected(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["body"] = ["Use `json.loads` then <br> render."]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [(codes.RAW_HTML, "steps[0].body[0]")]
    assert "'<br> render.'" in found[0].message


def test_html_inside_emphasis_or_link_text_is_rejected(
    lesson_data: Data, violations: Violations
) -> None:
    lesson_data["steps"][0]["body"] = ["**<b>bold</b>**", "[<i>x</i>](https://example.com)"]
    found = violations(lesson_data)
    assert [(i.code, i.path) for i in found] == [
        (codes.RAW_HTML, "steps[0].body[0]"),
        (codes.RAW_HTML, "steps[0].body[1]"),
    ]
