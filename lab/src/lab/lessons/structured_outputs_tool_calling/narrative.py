"""Scene builders, claims and `build_lesson` for structured-outputs-tool-calling."""

from __future__ import annotations

import json
from collections.abc import Callable

from lesson_contract import Lesson, MetricDef, Scene
from lesson_contract.authoring import (
    added,
    badge,
    callout,
    code,
    entity,
    flow,
    format_value,
    link,
    removed,
    scene,
    step,
    updated,
)

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.structured_outputs_tool_calling.dataset import EXCLUDED
from lab.lessons.structured_outputs_tool_calling.metrics import METRICS
from lab.lessons.structured_outputs_tool_calling.outputs import CallOutput

LESSON_ID = "structured-outputs-tool-calling"
TITLE = "Structured outputs & tool calling"
N_DROPPED = len(EXCLUDED)

_VARIANT_METRICS = (
    "prompt_only",
    "json_mode",
    "validate_retry",
    "strict_validated",
    "native_tools_5",
    "native_tools_48",
    "tool_shortlist_6",
)


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _mean_score(results: LessonResults, variant: str, key: str) -> float:
    values = [
        float(r.scores[key])
        for r in results.variants[variant].records
        if r.status == "ok" and r.scores.get(key) is not None
    ]
    return sum(values) / len(values) if values else 0.0


def _fmt_rate(value: float) -> str:
    return format_value(
        value,
        MetricDef(
            id="diag",
            label="diag",
            description="",
            format="percent",
            precision=1,
            unit=None,
            better="down",
        ),
    )


def _output(record: SampleRecord) -> CallOutput:
    return CallOutput.model_validate(record.output)


def _pick(
    results: LessonResults,
    variant: str,
    where: Callable[[SampleRecord], bool],
    *,
    prefer_id: str | None = None,
) -> SampleRecord:
    records = list(results.variants[variant].records)
    if prefer_id is not None:
        for record in records:
            if record.sample_id == prefer_id and where(record):
                return record
    return la.example(results, variant, where=where)


def _payload(text: str) -> str:
    return la.truncate_payload(text)


# --- Scenes -------------------------------------------------------------------------------


def _base_entities(
    *,
    sample_id: str,
    app_sub: str,
    validator_label: str,
    validator_status: str,
    validator_badges: list = (),
    function_label: str = "diabetes_prediction",
    function_status: str = "muted",
    tools_label: str | None = None,
    tools_status: str = "idle",
    tools_badges: list = (),
    schema_label: str | None = None,
    schema_sub: str | None = None,
    schema_status: str = "idle",
    schema_badges: list = (),
    shortlist: bool = False,
    shortlist_badge: str | None = None,
) -> list:
    entities = [
        entity("question", "client", "BFCL question", 0, 1, sublabel=sample_id),
        entity("app", "service", "App", 2, 1, status="active", sublabel=app_sub),
        entity("llm", "llm", "LLM", 4, 1, status="active", sublabel="via LiteLLM"),
        entity(
            "validator",
            "validator",
            validator_label,
            2,
            0,
            status=validator_status,  # type: ignore[arg-type]
            badges=validator_badges,
        ),
    ]
    if tools_label is None:
        entities.append(
            entity(
                "function",
                "tool",
                function_label,
                2,
                2,
                status=function_status,  # type: ignore[arg-type]
            )
        )
    else:
        entities.append(
            entity(
                "tools",
                "tool",
                tools_label,
                2,
                2,
                status=tools_status,  # type: ignore[arg-type]
                sublabel="stub results",
                badges=tools_badges,
            )
        )
    if schema_label is not None:
        entities.append(
            entity(
                "schema",
                "document",
                schema_label,
                4,
                0,
                status=schema_status,  # type: ignore[arg-type]
                sublabel=schema_sub,
                badges=schema_badges,
            )
        )
    if shortlist:
        entities.append(
            entity(
                "shortlist",
                "retriever",
                "Tool shortlist",
                4,
                2,
                status="active",
                sublabel="top 6 by embedding",
                badges=[badge(shortlist_badge, "info")] if shortlist_badge else (),
            )
        )
    return entities


def scene_prompt(results: LessonResults) -> Scene:
    m = la.fmt_metric(results, "prompt_only", "parse_failure_rate")
    try:
        rec = _pick(
            results,
            "prompt_only",
            lambda r: r.status == "ok" and r.scores.get("parsed") is False,
            prefer_id="simple_61",
        )
    except LookupError:
        rec = results.variants["prompt_only"].records[0]
    out = _output(rec)
    err = out.final.parse_error or "parse error"
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="prompt only",
            validator_label="json.loads",
            validator_status="error",
            validator_badges=[badge(f"{m} fail", "bad")],
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="parse"),
            link("app", "function", id="app-function", arrow="end", style="muted"),
        ],
        flows=[
            flow(
                "ask",
                "question",
                "app",
                payload=_payload(out.question or rec.sample_id),
            ),
            flow("prompt", "app", "llm", label="reply only with JSON", order=1),
            flow(
                "answer",
                "llm",
                "app",
                kind="response",
                order=2,
                payload=_payload(out.final.raw),
            ),
            flow("parse", "app", "validator", kind="error", order=3, label=_payload(err)[:40]),
        ],
    )


def scene_json(results: LessonResults) -> Scene:
    fail = la.fmt_metric(results, "json_mode", "parse_failure_rate")
    off = la.fmt_metric(results, "json_mode", "schema_violation_rate")
    try:
        rec = _pick(
            results,
            "json_mode",
            lambda r: r.status == "ok" and r.scores.get("valid") is False,
            prefer_id="simple_61",
        )
    except LookupError:
        rec = results.variants["json_mode"].records[0]
    out = _output(rec)
    args = json.dumps(out.call.arguments, ensure_ascii=False) if out.call else out.final.raw
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="JSON mode",
            validator_label="json.loads",
            validator_status="warning",
            validator_badges=[badge(f"{fail} fail", "warning"), badge(f"{off} off-spec", "bad")],
            function_status="error",
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="parse"),
            link("app", "function", id="app-function", arrow="end"),
        ],
        flows=[
            flow("ask", "question", "app"),
            flow("prompt", "app", "llm", label="JSON mode", order=1),
            flow("answer", "llm", "app", kind="response", order=2, payload=_payload(out.final.raw)),
            flow("parse", "app", "validator", kind="response", order=3, label="valid JSON"),
            flow(
                "call",
                "app",
                "function",
                kind="error",
                order=4,
                label="off-spec argument",
                payload=_payload(args),
            ),
        ],
    )


def scene_validate(results: LessonResults) -> Scene:
    off = la.fmt_metric(results, "validate_retry", "schema_violation_rate")
    try:
        rec = _pick(
            results,
            "validate_retry",
            lambda r: (
                r.status == "ok" and bool(_output(r).attempts) and len(_output(r).attempts) > 1
            ),
            prefer_id="simple_61",
        )
    except LookupError:
        rec = results.variants["validate_retry"].records[0]
    out = _output(rec)
    first = out.attempts[0]
    violation = (first.violations or [first.parse_error or "invalid"])[0]
    final_args = json.dumps(out.call.arguments, ensure_ascii=False) if out.call else out.final.raw
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="validate + 1 retry",
            validator_label="Validator",
            validator_status="active",
            validator_badges=[badge(f"{off} off-spec", "good")],
            function_status="active",
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="validate"),
            link("app", "function", id="app-function", arrow="end"),
        ],
        flows=[
            flow("ask", "question", "app"),
            flow("prompt", "app", "llm", order=1),
            flow("answer", "llm", "app", kind="response", order=2, payload=_payload(first.raw)),
            flow(
                "check",
                "app",
                "validator",
                kind="error",
                order=3,
                label="enum violation",
                payload=_payload(violation),
            ),
            flow(
                "retry",
                "app",
                "llm",
                order=4,
                label="retry + validation error",
                payload=_payload(violation),
            ),
            flow("fixed", "llm", "app", kind="response", order=5),
            flow("call", "app", "function", order=6, payload=_payload(final_args)),
        ],
    )


def scene_strict(results: LessonResults) -> Scene:
    retry = _fmt_rate(_mean_score(results, "strict_validated", "retried"))
    try:
        rec = _pick(
            results,
            "strict_validated",
            lambda r: r.status == "ok" and r.scores.get("parsed") is True,
            prefer_id="simple_61",
        )
    except LookupError:
        rec = results.variants["strict_validated"].records[0]
    out = _output(rec)
    preview = out.call.preview() if out.call else out.final.raw
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="strict schema",
            validator_label="Validator",
            validator_status="idle",
            validator_badges=[badge(f"{retry} retried", "neutral")],
            function_status="active",
            schema_label="Strict JSON Schema",
            schema_sub="from the function spec",
            schema_status="active",
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="validate"),
            link("app", "function", id="app-function", arrow="end"),
            link(
                "llm", "schema", id="llm-schema", arrow="none", style="dashed", label="constrains"
            ),
        ],
        flows=[
            flow("ask", "question", "app"),
            flow("prompt", "app", "llm", label="+ strict schema", order=1),
            flow("answer", "llm", "app", kind="response", order=2, payload=_payload(preview)),
            flow("check", "app", "validator", kind="response", order=3, label="passes"),
            flow("call", "app", "function", order=4),
        ],
    )


def scene_tools(results: LessonResults, *, size: int) -> Scene:
    variant = "native_tools_5" if size == 5 else "native_tools_48"
    tokens = la.fmt_metric(results, variant, "tokens_per_request")
    cost = la.fmt_metric(results, variant, "cost_per_1k_usd")
    try:
        rec = _pick(
            results,
            variant,
            lambda r: r.status == "ok" and r.scores.get("parsed") is True,
            prefer_id="multiple_2",
        )
    except LookupError:
        rec = results.variants[variant].records[0]
    out = _output(rec)
    preview = out.call.preview() if out.call else out.final.raw
    warning = size == 48
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="tool loop",
            validator_label="Validator",
            validator_status="idle",
            tools_label=f"{size} tools",
            tools_status="warning" if warning else "active",
            tools_badges=[badge(tokens, "warning")] if warning else (),
            schema_label="Tool schemas",
            schema_sub=f"{size} functions",
            schema_status="active",
            schema_badges=[badge(f"{cost} / 1k", "bad")] if warning else (),
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="validate"),
            link("app", "tools", id="app-tools", arrow="end"),
            link(
                "llm", "schema", id="llm-schema", arrow="none", style="dashed", label="constrains"
            ),
        ],
        flows=[
            flow("ask", "question", "app"),
            flow("prompt", "app", "llm", label=f"{size} tools", order=1),
            flow(
                "tool-call",
                "llm",
                "app",
                kind="response",
                order=2,
                payload=_payload(preview),
            ),
            flow("check", "app", "validator", order=3),
            flow("execute", "app", "tools", order=4, label="stub"),
            flow("result", "app", "llm", order=5, label="tool result"),
            flow("final", "llm", "app", kind="response", order=6),
            flow("reply", "app", "question", kind="response", order=7),
        ],
    )


def scene_shortlist(results: LessonResults) -> Scene:
    hit = _fmt_rate(_mean_score(results, "tool_shortlist_6", "shortlist_hit"))
    try:
        rec = _pick(
            results,
            "tool_shortlist_6",
            lambda r: r.status == "ok" and _output(r).shortlist is not None,
            prefer_id="multiple_2",
        )
    except LookupError:
        rec = results.variants["tool_shortlist_6"].records[0]
    out = _output(rec)
    names = ", ".join(out.shortlist or [])
    preview = out.call.preview() if out.call else out.final.raw
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="shortlist + tools",
            validator_label="Validator",
            validator_status="idle",
            tools_label="6 of 48 tools",
            tools_status="active",
            schema_label="Tool schemas",
            schema_sub="6 functions",
            schema_status="idle",
            shortlist=True,
            shortlist_badge=f"{hit} hit",
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="validate"),
            link("app", "tools", id="app-tools", arrow="end"),
            link("app", "shortlist", id="app-shortlist", arrow="end", label="top 6"),
            link(
                "llm", "schema", id="llm-schema", arrow="none", style="dashed", label="constrains"
            ),
        ],
        flows=[
            flow("ask", "question", "app"),
            flow("select", "app", "shortlist", order=1),
            flow("picked", "shortlist", "app", kind="response", order=2, payload=_payload(names)),
            flow("prompt", "app", "llm", label="6 tools", order=3),
            flow("tool-call", "llm", "app", kind="response", order=4, payload=_payload(preview)),
            flow("check", "app", "validator", order=5),
            flow("execute", "app", "tools", order=6, label="stub"),
            flow("result", "app", "llm", order=7, label="tool result"),
            flow("final", "llm", "app", kind="response", order=8),
        ],
    )


def scene_recap(results: LessonResults) -> Scene:
    hit = _fmt_rate(_mean_score(results, "tool_shortlist_6", "shortlist_hit"))
    rec = results.variants["tool_shortlist_6"].records[0]
    return scene(
        entities=_base_entities(
            sample_id=rec.sample_id,
            app_sub="layered guarantees",
            validator_label="Validator",
            validator_status="active",
            tools_label="6 of 48 tools",
            tools_status="idle",
            schema_label="Tool schemas",
            schema_status="active",
            shortlist=True,
            shortlist_badge=f"{hit} hit",
        ),
        links=[
            link("question", "app", id="question-app", arrow="both"),
            link("app", "llm", id="app-llm", arrow="both"),
            link("app", "validator", id="app-validator", arrow="end", label="validate"),
            link("app", "tools", id="app-tools", arrow="end"),
            link("app", "shortlist", id="app-shortlist", arrow="end", label="top 6"),
            link(
                "llm", "schema", id="llm-schema", arrow="none", style="dashed", label="constrains"
            ),
        ],
        flows=[flow("request", "question", "app")],
    )


# --- Code snippets ------------------------------------------------------------------------

PROMPT_CODE = """system = (
    "You can call these functions:\\n"
    f"{json.dumps(functions, indent=2)}\\n"
    'Reply ONLY with JSON: {"name": ..., "arguments": {...}}'
)
resp = await llm.ainvoke([("system", system), ("user", question)])
call = json.loads(resp.content)  # raises on fences and preambles
"""

JSON_CODE = """json_llm = llm.bind(response_format={"type": "json_object"})
call = json.loads((await json_llm.ainvoke(messages)).content)
diabetes_prediction(**call["arguments"])
# ValueError: activity_level 'lightly-active' is not one of [...]
"""

VALIDATE_CODE = """for attempt in range(2):
    resp = await json_llm.ainvoke(messages)
    call, errors = validate(resp.content, candidates)
    if not errors:
        break
    messages += [("assistant", resp.content),
                 ("user", f"Fix these errors and reply again:\\n{errors}")]
"""

STRICT_SCHEMA_CODE = """{
  "type": "object",
  "properties": {
    "name": {"type": "string", "enum": ["diabetes_prediction"]},
    "arguments": {
      "type": "object",
      "properties": {
        "weight": {"type": "integer"},
        "height": {"type": "integer"},
        "activity_level": {
          "type": "string",
          "enum": ["sedentary", "lightly active", "moderately active",
                   "very active", "extra active"]
        }
      },
      "required": ["weight", "height", "activity_level"],
      "additionalProperties": false
    }
  },
  "required": ["name", "arguments"],
  "additionalProperties": false
}"""

TOOL_CODE = """resp = await llm.bind_tools(tools).ainvoke(messages)
call = resp.tool_calls[0]
validate(call, tools)  # one retry on failure
messages.append(ToolMessage(STUB_RESULT, tool_call_id=call["id"]))
answer = await llm.ainvoke(messages)
"""

SHORTLIST_CODE = """vec = await embedder.aembed_query(question)
hits = index.search(vec, k=6)
bound = [by_name[h.id] for h in hits]
resp = await llm.bind_tools(bound).ainvoke(messages)
"""


def _strict_body(results: LessonResults) -> list[str]:
    calls = la.fmt_metric(results, "strict_validated", "llm_calls_per_request")
    base = la.fmt_metric(results, "validate_retry", "llm_calls_per_request")
    viol = la.fmt_metric(results, "strict_validated", "schema_violation_rate")
    accepted = any(
        (_output(r).json_schema_accepted is True)
        for r in results.variants["strict_validated"].records
        if r.status == "ok"
    )
    rejected = any(
        (_output(r).json_schema_accepted is False)
        for r in results.variants["strict_validated"].records
        if r.status == "ok"
    )
    p1 = (
        "With `response_format` set to a strict JSON Schema built from the same spec, the"
        " provider is asked to constrain decoding: only the declared function names, only"
        " declared keys, only enum values. Optional parameters become nullable, because"
        " strict mode requires every key."
    )
    if rejected and not accepted:
        p2 = (
            f"This provider accepted the schema but did not enforce it: the validator still"
            f" caught {viol} of responses. Calls per request are {calls} vs {base} with"
            f" validation alone."
        )
    else:
        p2 = (
            f"The validator and its single retry stay in place as a safety net. On this model,"
            f" calls per request are {calls} vs {base} with validation alone, and schema"
            f" violations are {viol}."
        )
    p3 = (
        "Strict mode is a provider feature, and support varies by model and gateway. The"
        " validator is the part you own, and it keeps working when you switch models."
    )
    return [p1, p2, p3]


def build_lesson(results: LessonResults) -> Lesson:
    n = next(iter(results.variants.values())).sample_size
    m = {
        v: {
            mid: la.fmt_metric(results, v, mid)
            for mid in (
                "parse_failure_rate",
                "schema_violation_rate",
                "success_rate",
                "latency_p50_ms",
                "tokens_per_request",
                "cost_per_1k_usd",
                "llm_calls_per_request",
            )
        }
        for v in _VARIANT_METRICS
    }
    retry_rate = _fmt_rate(_mean_score(results, "validate_retry", "retried"))
    hit_rate = _fmt_rate(_mean_score(results, "tool_shortlist_6", "shortlist_hit"))
    cached = results.variants["native_tools_48"].diagnostics.get("cached_prompt_share")
    cached_fmt = (
        format_value(
            float(cached),
            MetricDef(
                id="cached",
                label="cached",
                description="",
                format="percent",
                precision=0,
                unit=None,
                better="up",
            ),
        )
        if isinstance(cached, int | float)
        else "n/a"
    )

    existing = results.provenance.notes or ""
    extra_notes = [
        "Costs at OpenCode Go list prices (pricing.toml).",
        f"Sample: {n} BFCL v3 questions (stratified simple/multiple), seed 20261130.",
        f"{N_DROPPED} questions excluded as not expressible as a strict schema (all variants).",
        "BFCL simple/multiple tool results are stubs; correctness is judged on the tool call.",
        "Distractors are drawn from the full pinned function pool, independent of --sample.",
    ]
    merged = " ".join(
        part for part in [existing, *[note for note in extra_notes if note not in existing]] if part
    )
    provenance = results.provenance.model_copy(update={"notes": merged or None})

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": (
                'From "reply in JSON" to validated calls, strict schemas and a tool-calling'
                " loop, measured on real Berkeley Function Calling Leaderboard questions."
            ),
            "level": "intermediate",
            "minutes": 12,
            "layout": {"cols": 5, "rows": 3},
            "metrics": results.metrics or [s.definition for s in METRICS],
            "goals": [
                {"text": 'Why "reply only with JSON" breaks', "step": "prompt-and-pray"},
                {"text": "What JSON mode does and does not guarantee", "step": "json-mode"},
                {
                    "text": "Validation with one retry as the correctness layer",
                    "step": "validate-and-retry",
                },
                {"text": "Provider-enforced strict schemas", "step": "strict-schema"},
                {"text": "How a native tool-calling loop works", "step": "native-tool-calling"},
                {
                    "text": "Keeping large toolsets cheap with a shortlist",
                    "step": "tool-shortlist",
                },
            ],
            "steps": [
                step(
                    "prompt-and-pray",
                    short="Prompt & pray",
                    chapter="problem",
                    title='"Reply only with JSON" is a wish, not a contract',
                    body=[
                        (
                            'BFCL question `simple_61`: *"Predict whether a person with weight'
                            " 150lbs and height 5ft 10in who is lightly active will get type 2"
                            ' diabetes."* The app needs a call it can run:'
                            " `diabetes_prediction(weight, height, activity_level)`."
                        ),
                        (
                            f"The first version pastes the function spec into the system prompt,"
                            f" asks for JSON only, and calls `json.loads` on whatever comes"
                            f" back. On {n} real BFCL questions,"
                            f" **{m['prompt_only']['parse_failure_rate']}** of responses do not"
                            f" parse. The usual causes are a Markdown code fence, a sentence"
                            f" before the JSON, or a trailing remark."
                        ),
                        (
                            f"Even when it parses, only {m['prompt_only']['success_rate']} of"
                            f" calls are correct: right function, right argument values."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "A prompt instruction shifts probabilities. It does not change what"
                        " your parser accepts.",
                    ),
                    changes=[
                        added("Function spec pasted into the system prompt"),
                        added("json.loads on the raw response"),
                    ],
                    code=code("python", PROMPT_CODE, caption="Prompt-only extraction"),
                    scene=scene_prompt(results),
                    **la.step_fields(results, "prompt_only"),
                ),
                step(
                    "json-mode",
                    short="JSON mode",
                    chapter="technique",
                    title="JSON mode: always JSON, not always the call you need",
                    body=[
                        (
                            f'`response_format={{"type": "json_object"}}` makes the provider'
                            f" emit syntactically valid JSON. Parse failures go from"
                            f" {m['prompt_only']['parse_failure_rate']} to"
                            f" **{m['json_mode']['parse_failure_rate']}**."
                        ),
                        (
                            f"Syntax is not the spec, though."
                            f" **{m['json_mode']['schema_violation_rate']}** of responses parse"
                            f" but break the function's own rules. Typical cases are an enum"
                            f' value that does not exist (`"lightly-active"`), a number sent as'
                            f" a string, or a required argument left out. `json.loads` accepts"
                            f" all of them, and the failure shows up one hop later."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "JSON mode guarantees a JSON object. Whether it is the object your"
                        " function accepts is still up to the model.",
                    ),
                    changes=[
                        updated("Model constrained to valid JSON"),
                        updated(
                            f"Parse failures {m['prompt_only']['parse_failure_rate']} →"
                            f" {m['json_mode']['parse_failure_rate']}"
                        ),
                    ],
                    code=code("python", JSON_CODE),
                    scene=scene_json(results),
                    **la.step_fields(results, "json_mode"),
                ),
                step(
                    "validate-and-retry",
                    short="Validate & retry",
                    chapter="technique",
                    title="Turn the function spec into a validator, and retry once with its errors",
                    body=[
                        (
                            "Each BFCL function already declares its contract: required"
                            " arguments, types, enums. A small factory turns that spec into a"
                            " Pydantic model, so the app checks the call before running it."
                        ),
                        (
                            f"When validation fails, the app sends the model its own answer plus"
                            f" the validator's error, verbatim, and asks once more. The retry"
                            f" fired on {retry_rate} of requests. Schema violations go from"
                            f" {m['json_mode']['schema_violation_rate']} to"
                            f" **{m['validate_retry']['schema_violation_rate']}**, and correct"
                            f" calls reach {m['validate_retry']['success_rate']}."
                        ),
                        (
                            f"The price is the extra call:"
                            f" {m['validate_retry']['llm_calls_per_request']} calls and"
                            f" {m['validate_retry']['latency_p50_ms']} p50 per request."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Send the validator's message back as is. *\"Input should be"
                        " 'sedentary', 'lightly active', … \"* tells the model exactly what to"
                        " fix.",
                    ),
                    changes=[
                        added("Pydantic model generated from the function spec"),
                        added("One retry with the validation error"),
                        updated("Validator replaces json.loads"),
                    ],
                    code=code("python", VALIDATE_CODE),
                    in_production=[
                        (
                            "In extraction and agent systems I have shipped, the schema lives in"
                            " one place, a Pydantic model or a BAML type. The provider schema,"
                            " the validator and the retry prompt are all generated from it, so"
                            " they cannot drift apart. Most of the extraction incidents I have"
                            " debugged trace back to one of them being edited by hand."
                        ),
                        (
                            "One retry is usually enough. If the second attempt fails too, the"
                            " useful move is a typed error the caller can handle, not a third"
                            " attempt. A model that failed twice on the same input usually needs"
                            " a better prompt or a different contract."
                        ),
                    ],
                    scene=scene_validate(results),
                    **la.step_fields(results, "validate_retry"),
                ),
                step(
                    "strict-schema",
                    short="Strict schema",
                    chapter="technique",
                    title="Strict schemas move the contract into decoding",
                    body=_strict_body(results),
                    callout=callout(
                        "insight",
                        "Strict decoding prevents malformed output. The validator detects it."
                        " Production systems usually need both.",
                    ),
                    changes=[
                        added("Strict JSON Schema in response_format"),
                        updated("Optional params are nullable"),
                        updated("Validator kept as a safety net"),
                    ],
                    code=code("json", STRICT_SCHEMA_CODE, caption="Strict schema for simple_61"),
                    scene=scene_strict(results),
                    **la.step_fields(results, "strict_validated"),
                ),
                step(
                    "native-tool-calling",
                    short="Tool calling",
                    chapter="technique",
                    title="Native tool calling: the model picks the function",
                    body=[
                        (
                            "Now the app passes functions as `tools` and lets the model choose."
                            ' BFCL question `multiple_2`, *"What is the capital of Brazil?"*,'
                            " comes with `country_info.largest_city`, `country_info.capital` and"
                            " `country_info.population`. We pad every request to 5 tools with"
                            " functions from other BFCL questions."
                        ),
                        (
                            "The loop is: model returns a tool call, app validates it, app"
                            " executes it, model gets the result and writes the answer. **BFCL"
                            " `simple` and `multiple` functions are not executable**, so the"
                            " executor returns a stub. Correctness is judged on the tool call,"
                            " and the second model call measures what the loop costs."
                        ),
                        (
                            f"Correct calls: {m['native_tools_5']['success_rate']}. One request"
                            f" now costs {m['native_tools_5']['llm_calls_per_request']} model"
                            f" calls and {m['native_tools_5']['tokens_per_request']} tokens."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "Tool results here are stubs. Latency and cost include the loop, but"
                        " not a real API's response time.",
                    ),
                    changes=[
                        added("Functions passed as tools, 5 per request"),
                        added("Stub executor + second call for the answer"),
                        removed("Function spec in the system prompt"),
                    ],
                    code=code("python", TOOL_CODE),
                    scene=scene_tools(results, size=5),
                    **la.step_fields(results, "native_tools_5"),
                ),
                step(
                    "tool-sprawl",
                    short="Tool sprawl",
                    chapter="tradeoff",
                    title="48 tools: every request pays for every tool",
                    body=[
                        (
                            f"Real assistants accumulate tools. We pad the same requests to 48"
                            f" functions (the 5 from the previous step plus 43 more). Every tool"
                            f" schema is sent on every call, so tokens per request go from"
                            f" {m['native_tools_5']['tokens_per_request']} to"
                            f" **{m['native_tools_48']['tokens_per_request']}**, and cost per"
                            f" 1,000 requests from {m['native_tools_5']['cost_per_1k_usd']} to"
                            f" {m['native_tools_48']['cost_per_1k_usd']}."
                        ),
                        (
                            f"Correct calls move from {m['native_tools_5']['success_rate']} to"
                            f" {m['native_tools_48']['success_rate']} (95% intervals in the"
                            f" methodology note). Latency p50 is"
                            f" {m['native_tools_48']['latency_p50_ms']}."
                        ),
                        (
                            f"Part of the repeated prefix is billed at the provider's cache-read"
                            f" rate ({cached_fmt} of prompt tokens were cached). That softens"
                            f" the bill but not the context the model has to read."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Tool definitions are prompt tokens. A toolset grows linearly, and so"
                        " does the cost of every turn.",
                    ),
                    changes=[updated("5 → 48 tools per request")],
                    scene=scene_tools(results, size=48),
                    **la.step_fields(results, "native_tools_48"),
                ),
                step(
                    "tool-shortlist",
                    short="Shortlist",
                    chapter="technique",
                    title="Shortlist the tools per request",
                    body=[
                        (
                            "Before calling the model, embed the question and retrieve the 6"
                            " most similar tool descriptions out of the 48. Only those are"
                            " bound. The descriptions are embedded once, at startup."
                        ),
                        (
                            f"The expected function made the shortlist for {hit_rate} of"
                            f" questions. When it misses, the model cannot pick the right tool,"
                            f" so that rate is a ceiling on correctness. Tokens per request drop"
                            f" to **{m['tool_shortlist_6']['tokens_per_request']}**, cost per"
                            f" 1,000 requests to {m['tool_shortlist_6']['cost_per_1k_usd']}, and"
                            f" correct calls are {m['tool_shortlist_6']['success_rate']}."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Track the shortlist hit rate separately. A miss looks like a model"
                        " mistake, but the model never had a chance.",
                    ),
                    changes=[
                        added("Embedding index over 48 tool descriptions"),
                        added("Top-6 tools bound per request"),
                    ],
                    code=code("python", SHORTLIST_CODE),
                    in_production=[
                        (
                            "On agent systems with large tool catalogues, I have put tool"
                            " selection behind retrieval: embeddings over tool descriptions,"
                            " sometimes hybrid with keyword search, plus a few tools that are"
                            " always bound. The hit rate gets its own eval set, separate from"
                            " end-to-end accuracy."
                        ),
                        (
                            "Tool descriptions become retrieval documents, and they deserve the"
                            " same care: one clear sentence about when to use the tool, and no"
                            " marketing copy."
                        ),
                    ],
                    scene=scene_shortlist(results),
                    **la.step_fields(results, "tool_shortlist_6"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap: guarantees in layers",
                    body=[
                        (
                            f"Each layer removes one class of failure. JSON mode removes parse"
                            f" failures ({m['prompt_only']['parse_failure_rate']} →"
                            f" {m['json_mode']['parse_failure_rate']}). The validator with one"
                            f" retry removes off-spec calls"
                            f" ({m['json_mode']['schema_violation_rate']} →"
                            f" {m['validate_retry']['schema_violation_rate']}). Strict schemas"
                            f" make the retry rare where the provider enforces them. A shortlist"
                            f" keeps a large toolset from inflating every request"
                            f" ({m['native_tools_48']['tokens_per_request']} →"
                            f" {m['tool_shortlist_6']['tokens_per_request']} tokens)."
                        ),
                        (
                            f"Methodology: {n} BFCL v3 questions (half `simple`, half"
                            f" `multiple`), one pass per variant, temperature 0, through"
                            f" LiteLLM. Tool results are stubs. {N_DROPPED} questions whose"
                            f" functions cannot be expressed as a strict schema were excluded"
                            f" from every step."
                        ),
                    ],
                    scene=scene_recap(results),
                    metrics=la.step_fields(results, "tool_shortlist_6")["metrics"],
                    measurement=la.step_fields(results, "tool_shortlist_6")["measurement"],
                    trace_url=la.step_fields(results, "tool_shortlist_6")["trace_url"],
                ),
            ],
            "provenance": provenance,
        }
    )


CLAIMS = [
    Claim(
        "JSON mode lowers parse failures vs prompt-only",
        lambda r: (
            _rate(r, "json_mode", "parse_failure_rate")
            < _rate(r, "prompt_only", "parse_failure_rate")
        ),
    ),
    Claim(
        "JSON mode still produces calls that break the spec",
        lambda r: _rate(r, "json_mode", "schema_violation_rate") > 0,
    ),
    Claim(
        "Validation + one retry reduces violations",
        lambda r: (
            _rate(r, "validate_retry", "schema_violation_rate")
            < _rate(r, "json_mode", "schema_violation_rate")
        ),
    ),
    Claim(
        "The retry costs extra calls",
        lambda r: (
            _rate(r, "validate_retry", "llm_calls_per_request")
            > _rate(r, "json_mode", "llm_calls_per_request")
        ),
    ),
    Claim(
        "Strict schema needs no more retries than validation alone",
        lambda r: (
            _rate(r, "strict_validated", "llm_calls_per_request")
            <= _rate(r, "validate_retry", "llm_calls_per_request")
        ),
    ),
    Claim(
        "48 tools multiply tokens per request",
        lambda r: (
            _rate(r, "native_tools_48", "tokens_per_request")
            >= 4 * _rate(r, "native_tools_5", "tokens_per_request")
        ),
    ),
    Claim(
        "48 tools cost more per 1k",
        lambda r: (
            _rate(r, "native_tools_48", "cost_per_1k_usd")
            > _rate(r, "native_tools_5", "cost_per_1k_usd")
        ),
    ),
    Claim(
        "The shortlist brings tokens back near the 5-tool level",
        lambda r: (
            _rate(r, "tool_shortlist_6", "tokens_per_request")
            < 0.5 * _rate(r, "native_tools_48", "tokens_per_request")
        ),
    ),
]
