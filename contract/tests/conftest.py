from __future__ import annotations

import copy
import datetime as dt
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lesson_contract import Issue, Lesson
from lesson_contract.parsing import issues_from_error

TODAY = dt.date(2026, 11, 30)
CONTRACT_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = CONTRACT_DIR.parent
FIXTURE_PATH = CONTRACT_DIR / "fixtures" / "structured-outputs-tool-calling.example.json"

Data = dict[str, Any]
Violations = Callable[[Data], list[Issue]]

_USER: Data = {
    "id": "user",
    "kind": "client",
    "label": "User",
    "sublabel": None,
    "col": 0,
    "row": 0,
    "status": "idle",
    "badges": [],
}
_APP: Data = {
    "id": "app",
    "kind": "service",
    "label": "App",
    "sublabel": "FastAPI",
    "col": 1,
    "row": 0,
    "status": "active",
    "badges": [],
}
_LLM: Data = {
    "id": "llm",
    "kind": "llm",
    "label": "LLM",
    "sublabel": "via LiteLLM",
    "col": 2,
    "row": 0,
    "status": "active",
    "badges": [{"text": "strict", "tone": "info"}],
}
_VALIDATOR: Data = {
    "id": "validator",
    "kind": "validator",
    "label": "Pydantic",
    "sublabel": None,
    "col": 1,
    "row": 1,
    "status": "active",
    "badges": [],
}


def _link(id_: str, source: str, target: str) -> Data:
    return {
        "id": id_,
        "source": source,
        "target": target,
        "label": None,
        "style": "solid",
        "arrow": "both",
    }


def _flow(id_: str, path: list[str], order: int, kind: str = "request") -> Data:
    return {
        "id": id_,
        "path": path,
        "kind": kind,
        "label": None,
        "payload": None,
        "order": order,
        "duration_ms": None,
    }


def _step(id_: str, chapter: str, *, with_validator: bool, in_production: list[str]) -> Data:
    entities = [_USER, _APP, _LLM] + ([_VALIDATOR] if with_validator else [])
    links = [_link("user-app", "user", "app"), _link("app-llm", "app", "llm")]
    if with_validator:
        links.append(_link("app-validator", "app", "validator"))
    return {
        "id": id_,
        "short": id_.replace("-", " ").capitalize()[:20],
        "chapter": chapter,
        "title": f"Step {id_}",
        "body": ["The app asks the model for a `search_flights` call."],
        "callout": None,
        "changes": [],
        "code": None,
        "in_production": in_production,
        "metrics": {"success_rate": 0.79, "latency_p50_ms": 1240.0, "tokens_per_request": 820.0},
        "measurement": {"variant": f"variant_{id_.replace('-', '_')}", "sample_size": 200},
        "trace_url": None,
        "scene": {
            "entities": copy.deepcopy(entities),
            "links": links,
            "flows": [_flow("ask", ["user", "app"], 0), _flow("prompt", ["app", "llm"], 1)],
            "groups": [],
        },
    }


def minimal_lesson_data() -> Data:
    """Smallest realistic valid lesson: problem -> technique -> recap on a 4x2 grid."""
    return {
        "schema_version": 1,
        "id": "flight-search-extraction",
        "title": "Flight search extraction",
        "summary": "Turning a travel question into a validated search_flights call.",
        "level": "beginner",
        "minutes": 5,
        "layout": {"cols": 4, "rows": 2},
        "metrics": [
            {
                "id": "success_rate",
                "label": "Correct calls",
                "description": "BFCL AST match.",
                "format": "percent",
                "precision": 0,
                "unit": None,
                "better": "up",
            },
            {
                "id": "latency_p50_ms",
                "label": "Latency p50",
                "description": "Median end to end.",
                "format": "duration_ms",
                "precision": 0,
                "unit": None,
                "better": "down",
            },
            {
                "id": "tokens_per_request",
                "label": "Tokens / request",
                "description": "Mean tokens.",
                "format": "integer",
                "precision": 0,
                "unit": "tokens",
                "better": "down",
            },
        ],
        "goals": [{"text": "Why strict schemas matter", "step": "add-validator"}],
        "steps": [
            _step("prompt-only", "problem", with_validator=False, in_production=[]),
            _step(
                "add-validator",
                "technique",
                with_validator=True,
                in_production=["Validators with one retry caught most wrong values."],
            ),
            _step("recap", "recap", with_validator=True, in_production=[]),
        ],
        "provenance": {
            "placeholder": False,
            "run_date": "2026-11-29",
            "lab_commit": "a1b2c3d",
            "models": [{"role": "generator", "name": "chat-small"}],
            "datasets": [
                {
                    "name": "BFCL v3",
                    "url": "https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard",
                    "license": "Apache-2.0",
                    "subset": None,
                    "sample_size": 200,
                    "revision": None,
                }
            ],
            "notes": None,
        },
    }


def collect_violations(data: Data, today: dt.date = TODAY) -> list[Issue]:
    try:
        Lesson.model_validate(data, context={"today": today})
    except ValidationError as err:
        return issues_from_error(err)
    return []


@pytest.fixture
def lesson_data() -> Data:
    return minimal_lesson_data()


@pytest.fixture
def violations() -> Violations:
    return collect_violations


@pytest.fixture
def fixture_text() -> str:
    return FIXTURE_PATH.read_text(encoding="utf-8")
