"""Fixture paths and helpers for observability-langfuse tests."""

from __future__ import annotations

import json
from pathlib import Path

from lab.lessons.observability_langfuse.dataset import IntentSample, parse_jsonl

REPO = Path(__file__).resolve().parents[3]
DATASET_DIR = REPO / "tests" / "fixtures" / "datasets" / "observability-langfuse"
LANGFUSE_DIR = REPO / "tests" / "fixtures" / "langfuse"


def load_fixture_samples() -> list[IntentSample]:
    return parse_jsonl((DATASET_DIR / "banking77_10.jsonl").read_text())


def load_trace(name: str) -> list[dict]:
    return json.loads((LANGFUSE_DIR / name).read_text())
