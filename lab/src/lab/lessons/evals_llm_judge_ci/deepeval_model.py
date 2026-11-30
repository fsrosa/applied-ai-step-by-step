"""DeepEval's judge model over the lab's metered gateway.

Every DeepEval call goes through `ctx.chat`, so it is priced, ledgered, traced and replayable,
and nothing reaches OpenAI, the Confident AI cloud or a hosted System One ("Jev") model. Metrics
run with `eval_mode="llm"`. The adapter returns no log probabilities, so G-Eval uses the raw
integer score (no probability weighting).
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ValidationError

from lab.lesson_api import JSON, Message, RunContext

# Before the first deepeval import: no telemetry, no update check, no `.env` loading.
for _name, _value in (
    ("DEEPEVAL_TELEMETRY_OPT_OUT", "1"),
    ("DEEPEVAL_UPDATE_WARNING_OPT_IN", "0"),
    ("DEEPEVAL_GRPC_LOGGING", "0"),
    ("DEEPEVAL_DISABLE_DOTENV", "1"),
):
    os.environ.setdefault(_name, _value)

from deepeval.models import DeepEvalBaseLLM  # noqa: E402

if TYPE_CHECKING:
    from deepeval.metrics import FaithfulnessMetric, GEval


class JudgeFormatError(ValueError):
    """The judge's reply did not match the schema DeepEval asked for."""


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """A pydantic JSON Schema made acceptable to strict structured outputs: every object lists
    all its properties as required and forbids others; `default` and `title` are dropped."""

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        out = {k: walk(v) for k, v in node.items() if k not in ("default", "title")}
        if out.get("type") == "object" and isinstance(out.get("properties"), dict):
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    result: dict[str, Any] = walk(schema)
    return result


def response_format(schema: type[BaseModel]) -> JSON:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": schema.__name__.lower(),
            "strict": True,
            "schema": strict_schema(schema.model_json_schema()),
        },
    }


class GatewayDeepEvalModel(DeepEvalBaseLLM):  # type: ignore[no-untyped-call]
    """One instance per sample: it carries that sample's `RunContext`."""

    def __init__(self, ctx: RunContext, role: str = "judge") -> None:
        self._ctx = ctx
        self._role = role
        super().__init__(model=f"lab-gateway-{role}")

    def load_model(self, *args: Any, **kwargs: Any) -> GatewayDeepEvalModel:
        return self

    def get_model_name(self, *args: Any, **kwargs: Any) -> str:
        return f"lab-gateway-{self._role}"

    def supports_log_probs(self) -> bool:
        return False

    def supports_structured_outputs(self) -> bool:
        return True

    def supports_json_mode(self) -> bool:
        return True

    def supports_temperature(self) -> bool:
        return True

    def generate(self, *args: Any, **kwargs: Any) -> str:
        raise NotImplementedError("GatewayDeepEvalModel is async only; use a_measure")

    async def a_generate(
        self, prompt: str, schema: type[BaseModel] | None = None, **kwargs: Any
    ) -> Any:
        result = await self._ctx.chat(
            self._role,
            [Message(role="user", content=prompt)],
            response_format=response_format(schema) if schema is not None else None,
        )
        text = result.content or ""
        if schema is None:
            return text
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            raise JudgeFormatError(f"{schema.__name__}: {exc.errors()[0]['msg']}") from None


def faithfulness_metric(ctx: RunContext, threshold: float) -> FaithfulnessMetric:
    from deepeval.metrics import FaithfulnessMetric

    return FaithfulnessMetric(
        threshold=threshold,
        model=GatewayDeepEvalModel(ctx),
        include_reason=False,
        eval_mode="llm",
        async_mode=True,
    )


def rubric_metric(
    ctx: RunContext,
    criteria: str,
    steps: list[str],
    bands: list[tuple[tuple[int, int], str]],
    threshold: float,
) -> GEval:
    from deepeval.metrics import GEval
    from deepeval.metrics.g_eval import Rubric
    from deepeval.test_case import SingleTurnParams

    return GEval(
        name="Consistency",
        criteria=criteria,
        evaluation_steps=steps,
        rubric=[Rubric(score_range=r, expected_outcome=o) for r, o in bands],
        evaluation_params=[SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT],
        model=GatewayDeepEvalModel(ctx),
        threshold=threshold,
        async_mode=True,
    )
