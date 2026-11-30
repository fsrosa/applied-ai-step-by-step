"""Committed BFCL subset and helpers for unit / fake-gateway tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lab.lessons.structured_outputs_tool_calling.dataset import (
    ANSWER_FILES,
    QUESTION_FILES,
    BfclSample,
    Function,
    function_pool,
    parse_rows,
)

FIXTURES = Path(__file__).parents[2] / "fixtures"
DATASET_DIR = FIXTURES / "datasets" / "structured-outputs-tool-calling"
RESULTS_DIR = FIXTURES / "results" / "structured-outputs-tool-calling"

# Fixture files use .jsonl; Hub files use .json. Map Hub paths → fixture paths.
_FILE_MAP = {
    QUESTION_FILES["simple"]: DATASET_DIR / "BFCL_v3_simple.jsonl",
    QUESTION_FILES["multiple"]: DATASET_DIR / "BFCL_v3_multiple.jsonl",
    ANSWER_FILES["simple"]: DATASET_DIR / "possible_answer_simple.jsonl",
    ANSWER_FILES["multiple"]: DATASET_DIR / "possible_answer_multiple.jsonl",
}


def load_fixture_rows() -> tuple[list[BfclSample], dict[str, str], tuple[Function, ...]]:
    simple = parse_rows(
        "simple",
        _FILE_MAP[QUESTION_FILES["simple"]].read_text(),
        _FILE_MAP[ANSWER_FILES["simple"]].read_text(),
    )
    multiple = parse_rows(
        "multiple",
        _FILE_MAP[QUESTION_FILES["multiple"]].read_text(),
        _FILE_MAP[ANSWER_FILES["multiple"]].read_text(),
    )
    samples = simple.samples + multiple.samples
    dropped = simple.dropped | multiple.dropped
    pool = function_pool(
        [
            _FILE_MAP[QUESTION_FILES["simple"]].read_text(),
            _FILE_MAP[QUESTION_FILES["multiple"]].read_text(),
        ]
    )
    return samples, dropped, pool


def sample_by_id(sample_id: str) -> BfclSample:
    samples, _, _ = load_fixture_rows()
    for sample in samples:
        if sample.id == sample_id:
            return sample
    raise KeyError(sample_id)


class FixtureFiles:
    """Serves the committed BFCL subset under the Hub filenames `BfclSource` expects."""

    def __init__(self, tmp: Path | None = None) -> None:
        self._tmp = tmp

    async def file(self, info: Any, filename: str) -> Path:
        path = _FILE_MAP.get(filename)
        if path is None or not path.exists():
            raise FileNotFoundError(filename)
        return path
