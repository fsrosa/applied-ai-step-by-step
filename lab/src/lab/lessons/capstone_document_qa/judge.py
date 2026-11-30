"""Ragas FactualCorrectness through the metered `judge` role (inside `ctx.unmeasured`)."""

from __future__ import annotations

import contextlib
import math
from typing import Any

from lab.lesson_api import RunContext
from lab.lessons.rag_hybrid_rerank.judge import gateway_judge_llm


def _value(result: Any) -> float | None:
    value = float(result.value)
    return None if math.isnan(value) else value


async def judge(
    question: str, answer: str, reference: str, ctx: RunContext
) -> dict[str, float | None]:
    """Answer correctness in [0, 1]; parse failures become None (not a crash)."""
    del question  # FactualCorrectness compares response vs reference only.
    from ragas.metrics.collections import FactualCorrectness

    llm = gateway_judge_llm(ctx)
    scores: dict[str, float | None] = {"answer_correctness": None}
    with contextlib.suppress(ValueError):
        scores["answer_correctness"] = _value(
            await FactualCorrectness(llm=llm, mode="f1").ascore(
                response=answer, reference=reference
            )
        )
    return scores
