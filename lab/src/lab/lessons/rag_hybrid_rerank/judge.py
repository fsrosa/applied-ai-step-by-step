"""Ragas judge: faithfulness and factual correctness, through the metered `judge` role.

Ragas 0.4 collections metrics take an instructor-style LLM (`agenerate(prompt, model)`). The
adapter below sends each prompt as one `judge` chat call in JSON mode, so every judge call is
timed, priced, ledgered and replayed like any other gateway call. Ragas is imported lazily:
the registry imports every lesson, and Ragas is slow to import.
"""

from __future__ import annotations

import contextlib
import math
import os
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from lab.lesson_api import Message, RunContext

JUDGE_MAX_TOKENS = 1024
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def parse_json_reply[M: BaseModel](text: str, model: type[M]) -> M:
    """The reply as `model`; tolerates a Markdown code fence around the JSON."""
    return model.model_validate_json(_FENCE.sub("", text.strip()))


def gateway_judge_llm(ctx: RunContext) -> Any:
    os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")
    from ragas.llms.base import InstructorBaseRagasLLM

    class GatewayJudgeLLM(InstructorBaseRagasLLM):  # type: ignore[misc]
        def generate(self, prompt: str, response_model: type[Any]) -> Any:
            raise NotImplementedError("the lab judge is async only")

        async def agenerate(self, prompt: str, response_model: type[Any]) -> Any:
            result = await ctx.chat(
                "judge",
                [Message(role="user", content=prompt)],
                response_format={"type": "json_object"},
                max_tokens=JUDGE_MAX_TOKENS,
            )
            return parse_json_reply(result.content or "", response_model)

    return GatewayJudgeLLM()


def _value(result: Any) -> float | None:
    value = float(result.value)
    return None if math.isnan(value) else value


async def judge(
    question: str, answer: str, contexts: Sequence[str], reference: str, ctx: RunContext
) -> dict[str, float | None]:
    """Scores in [0, 1]; a metric whose judge reply cannot be parsed is None (not a crash)."""
    from ragas.metrics.collections import FactualCorrectness, Faithfulness

    llm = gateway_judge_llm(ctx)
    scores: dict[str, float | None] = {"faithfulness": None, "answer_correctness": None}
    with contextlib.suppress(ValueError):
        scores["faithfulness"] = _value(
            await Faithfulness(llm=llm).ascore(
                user_input=question, response=answer, retrieved_contexts=list(contexts)
            )
        )
    with contextlib.suppress(ValueError):
        scores["answer_correctness"] = _value(
            await FactualCorrectness(llm=llm, mode="f1").ascore(
                response=answer, reference=reference
            )
        )
    return scores
