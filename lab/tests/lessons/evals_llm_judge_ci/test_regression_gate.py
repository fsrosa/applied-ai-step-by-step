"""CI regression gate: runs on recorded verdicts only (no API key, no network)."""

from __future__ import annotations

from pathlib import Path

from lab.lessons.evals_llm_judge_ci.gate import gate
from tests.lessons.evals_llm_judge_ci.fixtures import RESULTS_DIR, gate_verdicts


def test_the_engaging_prompt_fails_and_the_aa_rerun_passes() -> None:
    verdicts = gate_verdicts()
    assert set(verdicts) >= {"sut_v1", "sut_v2", "sut_v1_rerun"}
    assert gate(verdicts["sut_v1"], verdicts["sut_v2"]).status == "fail"
    assert gate(verdicts["sut_v1"], verdicts["sut_v1_rerun"]).status == "pass"


def test_the_fixture_contains_no_article_or_summary_text() -> None:
    text = (RESULTS_DIR / "gate_verdicts.json").read_text().lower()
    for needle in ("cnn", "article", "summary", "sterling", "whale", "donald"):
        assert needle not in text
    # Ids and booleans only.
    assert Path(RESULTS_DIR / "gate_verdicts.json").stat().st_size < 8_000
