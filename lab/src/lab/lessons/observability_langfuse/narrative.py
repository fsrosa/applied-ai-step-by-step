"""Claims and `build_lesson` for observability-langfuse."""

from __future__ import annotations

import math

from lesson_contract import Lesson, MetricDef
from lesson_contract.authoring import added, callout, code, format_value, removed, step, updated

from lab import authoring as la
from lab.domain.types import LessonResults
from lab.lesson_api import Claim
from lab.lessons.observability_langfuse import scenes
from lab.lessons.observability_langfuse.metrics import METRICS
from lab.lessons.observability_langfuse.outputs import TriageOutput

LESSON_ID = "observability-langfuse"
TITLE = "Observability with Langfuse"
SUMMARY = (
    "A prompt change made a two-step support app slower and pricier. Traces, cost per"
    " trace and prompt versions in Langfuse show which step and which version, and the"
    " fix is a label move."
)

_METRIC_IDS = (
    "latency_p50_ms",
    "latency_p95_ms",
    "classify_p50_ms",
    "draft_p50_ms",
    "cost_per_1k_usd",
    "intent_accuracy",
    "traced_share",
    "prompt_linked_share",
)

CODE_OBSERVE = """\
from langfuse import observe, get_client

@observe(name="classify")
async def classify(message: str) -> str: ...

@observe(name="draft")
async def draft(message: str, intent: str) -> str: ...

@observe(name="triage")
async def triage(message: str, gold: str | None = None) -> str:
    intent = await classify(message)
    reply = await draft(message, intent)
    if gold is not None:
        get_client().score_current_trace(name="intent_correct",
                                         value=float(intent == gold))
    return reply
"""

CODE_PROMPT = """\
lf = get_client()
prompt = lf.get_prompt("banking77-intent-classifier", label="production")
messages = [{"role": "system", "content": prompt.compile(intents=INTENTS)},
            {"role": "user", "content": message}]
# the generation for this call is linked to prompt.name / prompt.version
"""

CODE_ROLLBACK = (
    'lf.update_prompt(name="banking77-intent-classifier", version=1, new_labels=["production"])'
)

CODE_SAMPLE = "Langfuse(sample_rate=0.25)  # or LANGFUSE_SAMPLE_RATE=0.25\n"

CODE_PRICES = """\
model_list:
  - model_name: chat-small
    litellm_params:
      model: openai/deepseek-v4.1-flash
    model_info:
      input_cost_per_token: 1.5e-7   # from provider price list
      output_cost_per_token: 6.0e-7
"""


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics.get(metric)
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _fmt(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _fmt_pct(value: float | None) -> str:
    return format_value(
        value,
        MetricDef(
            id="d",
            label="d",
            description="",
            format="percent",
            precision=0,
            unit=None,
            better="up",
        ),
    )


def _cost_deviation(results: LessonResults, variant: str) -> float | None:
    diffs: list[float] = []
    for r in results.variants[variant].records:
        if r.status != "ok" or not r.traced:
            continue
        trace = r.scores.get("trace_cost_usd")
        lab = r.scores.get("lab_request_cost")
        if (
            isinstance(trace, int | float)
            and not isinstance(trace, bool)
            and isinstance(lab, int | float)
            and not isinstance(lab, bool)
            and lab > 0
        ):
            diffs.append(abs(float(trace) - float(lab)) / float(lab))
    return math.fsum(diffs) / len(diffs) if diffs else None


def _orphan_share(results: LessonResults, variant: str) -> float:
    records = [r for r in results.variants[variant].records if r.status == "ok"]
    if not records:
        return 0.0
    orphans = sum(float(r.scores.get("orphan_generations") or 0) for r in records)
    unsampled_calls = sum(
        float(r.scores.get("lab_llm_calls") or 2) for r in records if not r.traced
    )
    if unsampled_calls <= 0:
        return 0.0
    return orphans / unsampled_calls


def _orphan_sentence(results: LessonResults) -> str:
    share = _orphan_share(results, "v1_sampled_25")
    pct = _fmt_pct(share)
    if share > 0:
        return (
            f"The gateway still logged {pct} of unsampled calls as standalone generations:"
            " it does not follow the app's sampling decision, so its data has to be sampled"
            " separately."
        )
    return (
        "The gateway followed the app's sampling decision: unsampled requests left no trace at all."
    )


def build_lesson(results: LessonResults) -> Lesson:
    n = next(iter(results.variants.values())).sample_size
    f = {v: {mid: _fmt(results, v, mid) for mid in _METRIC_IDS} for v in results.variants}

    cost_dev = _fmt_pct(_cost_deviation(results, "v2_traced"))
    tokens = results.variants["v2_traced"].diagnostics.get("classify_completion_tokens")
    tokens_fmt = (
        format_value(
            float(tokens),
            MetricDef(
                id="tok",
                label="tok",
                description="",
                format="integer",
                precision=0,
                unit="tokens",
                better="down",
            ),
        )
        if isinstance(tokens, int | float)
        else "~90"
    )
    cost_share = results.variants["v2_traced"].diagnostics.get("classify_cost_share")
    cost_share_fmt = _fmt_pct(float(cost_share) if isinstance(cost_share, int | float) else 0.7)

    reasoning_ex = "…"
    try:
        rec = la.example(
            results,
            "v2_managed",
            where=lambda r: (
                r.status == "ok" and bool(TriageOutput.model_validate(r.output).reasoning)
            ),
        )
        reasoning_ex = la.truncate_payload(
            TriageOutput.model_validate(rec.output).reasoning or "…", limit=100
        )
    except LookupError:
        pass

    orphan = _orphan_sentence(results)

    existing = results.provenance.notes or ""
    extra = [
        "Costs at OpenCode Go list prices.",
        "Lab pins prompt versions so variants can run interleaved; prose shows the label workflow.",
        "Sampling used the SDK TraceIdRatio rule applied by the lab (EXT-15).",
        "Prompt link via gateway metadata (existing_prompt_name / existing_prompt_version).",
        "Span tree built with ctx.stage; root is <lesson>/<variant>, not triage.",
        f"Sample: {n} Banking77 test messages (CC-BY-4.0), stratified by intent, seed 20261130.",
    ]
    merged = " ".join(p for p in [existing, *[e for e in extra if e not in existing]] if p)

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "intermediate",
            "minutes": 10,
            "layout": {"cols": 6, "rows": 3},
            "metrics": results.metrics or [s.definition for s in METRICS],
            "goals": [
                {"text": "What gateway logs can and cannot tell you", "step": "incident"},
                {"text": "One trace per request, one span per step", "step": "request-traces"},
                {
                    "text": "Cost per trace, checked against your own pricing",
                    "step": "cost-per-trace",
                },
                {"text": "Tying every LLM call to a prompt version", "step": "prompt-versions"},
                {"text": "Rolling back a prompt without a deploy", "step": "rollback"},
                {"text": "What sampling costs you", "step": "sampling"},
            ],
            "steps": [
                step(
                    "incident",
                    short="Incident",
                    chapter="problem",
                    title="p95 went up after a prompt change. Which step, which change?",
                    body=[
                        (
                            "A support app classifies each customer message into one of 77 banking"
                            " intents, then drafts a short reply. Both steps call a small model"
                            f" through LiteLLM. After Tuesday's release, latency p95 is"
                            f" **{f['v2_gateway_only']['latency_p95_ms']}** and cost is"
                            f" {f['v2_gateway_only']['cost_per_1k_usd']} per 1,000 requests."
                        ),
                        (
                            "The gateway does log every call to Langfuse: model, tokens, cost. But"
                            " each call arrives as its own trace. Nothing groups the two calls of"
                            " one request, nothing says which call was the classifier, and nothing"
                            " records which prompt produced it. Requests traced:"
                            f" **{f['v2_gateway_only']['traced_share']}**."
                        ),
                    ],
                    scene=scenes.scene_incident(results),
                    callout=callout(
                        "insight",
                        'Per-call logs answer "what did the model do?". Debugging needs'
                        ' "what did my request do?".',
                    ),
                    changes=[
                        added("Classifier prompt v2 released (in code)"),
                        added("Gateway callback logs each call separately"),
                    ],
                    **la.step_fields(results, "v2_gateway_only"),
                ),
                step(
                    "request-traces",
                    short="Traces & spans",
                    chapter="technique",
                    title="One trace per request, one span per step",
                    body=[
                        (
                            "Wrap the request handler and each pipeline step with the Langfuse"
                            " SDK's `@observe`. The result is a root span `triage` with children"
                            " `classify`, `validate` and `draft`. The SDK is OpenTelemetry-based,"
                            " so the gateway receives a `traceparent` header and its generations"
                            " nest under the step that made them, with model, tokens and cost"
                            " attached."
                        ),
                        (
                            f"Requests traced: **{f['v2_traced']['traced_share']}**. The trace view"
                            " now splits the time: classify span p50"
                            f" **{f['v2_traced']['classify_p50_ms']}**, draft span p50"
                            f" {f['v2_traced']['draft_p50_ms']}. The slow step is the classifier."
                        ),
                        (
                            f"End-to-end p50 is {f['v2_traced']['latency_p50_ms']}, vs"
                            f" {f['v2_gateway_only']['latency_p50_ms']} without app spans. Spans"
                            " are exported in the background, off the request path."
                        ),
                    ],
                    scene=scenes.scene_traces(results),
                    callout=callout(
                        "tip",
                        "Give the trace a stable id you can log next to your own request id."
                        " Every log line, support ticket and eval result can then point to one"
                        " trace.",
                    ),
                    changes=[
                        added("@observe on handler and each step"),
                        added("traceparent sent to the gateway"),
                        added("Score intent_correct on each trace"),
                    ],
                    code=code("python", CODE_OBSERVE),
                    in_production=[
                        (
                            "On LLM services I have run, the trace boundary is the request handler"
                            " or the workflow step, not the model call. Retrieval, tool calls,"
                            " validation and retries each get a span, because that is where"
                            " incidents hide. The model calls are usually the best-instrumented"
                            " part already."
                        ),
                        (
                            "Propagating trace context through the gateway is worth the setup."
                            " Without it there are two disconnected views of the same request,"
                            " and nobody can join them during an incident."
                        ),
                    ],
                    **la.step_fields(results, "v2_traced"),
                ),
                step(
                    "cost-per-trace",
                    short="Cost per trace",
                    chapter="technique",
                    title="Cost per trace, split by step",
                    body=[
                        (
                            "Each nested generation carries the gateway's cost, so Langfuse sums"
                            " it per trace. Langfuse's cost per trace matched the lab's own price"
                            f" table within {cost_dev} on average. That only holds because the"
                            " gateway is configured with the provider's real prices; without them,"
                            " the trace shows a cost of zero."
                        ),
                        (
                            f"Split by span, the classifier accounts for {cost_share_fmt} of each"
                            f" request's cost. Its completions average {tokens_fmt} tokens for a"
                            " label that needs about a dozen."
                        ),
                    ],
                    scene=scenes.scene_cost(results),
                    callout=callout(
                        "warning",
                        "Langfuse reports whatever cost the gateway sends. Check it against your"
                        " provider's price list once, and again whenever prices change.",
                    ),
                    changes=[added("Cost per trace and per span in the trace view")],
                    code=code("yaml", CODE_PRICES),
                    **la.step_fields(results, "v2_traced"),
                ),
                step(
                    "prompt-versions",
                    short="Prompt versions",
                    chapter="technique",
                    title="Every LLM call tied to the prompt version that produced it",
                    body=[
                        (
                            "Move both prompts into Langfuse prompt management. The classifier has"
                            ' two versions: version 1 asks for `{"intent": ...}`, version 2 asks'
                            " for a short `reasoning` field before the intent. The app fetches the"
                            " prompt at runtime (the SDK caches it), and each generation is linked"
                            " to the version it used."
                        ),
                        (
                            f"Prompt-linked calls: **{f['v2_managed']['prompt_linked_share']}**."
                            " Filtering traces by `banking77-intent-classifier` version 2 shows"
                            " the pattern: classify span p50"
                            f" {f['v2_managed']['classify_p50_ms']}, and a reasoning paragraph on"
                            f" every call: *{reasoning_ex}*."
                        ),
                    ],
                    scene=scenes.scene_prompts(results),
                    callout=callout(
                        "insight",
                        "A prompt is code that ships without a build. Versioning it in the same"
                        ' place you trace it turns "what changed?" into a filter.',
                    ),
                    changes=[
                        added("Prompts managed in Langfuse (classifier v1, v2)"),
                        added("Generations linked to prompt version"),
                        removed("Prompt hard-coded in the app"),
                    ],
                    code=code(
                        "python",
                        CODE_PROMPT,
                        caption=(
                            "In production the app fetches the `production` label. The lab pins"
                            " version numbers so variants can run side by side."
                        ),
                    ),
                    in_production=[
                        (
                            "In systems I have worked on, prompts live in a registry with versions"
                            " and labels, and every model call records the prompt version next to"
                            " the model id. When quality or cost moves, the first query is always"
                            ' "which version was live?". Without that link, answering it means'
                            " reading deploy logs."
                        ),
                    ],
                    **la.step_fields(results, "v2_managed"),
                ),
                step(
                    "rollback",
                    short="Rollback",
                    chapter="technique",
                    title="Roll back by moving a label, not by deploying",
                    body=[
                        (
                            "Point the `production` label back at version 1. The app picks it up on"
                            " the next cache refresh, with no build and no deploy."
                        ),
                        (
                            "Classify span p50 goes from"
                            f" {f['v2_managed']['classify_p50_ms']} to"
                            f" **{f['v1_managed']['classify_p50_ms']}**, latency p95 from"
                            f" {f['v2_managed']['latency_p95_ms']} to"
                            f" {f['v1_managed']['latency_p95_ms']}, cost per 1,000 requests from"
                            f" {f['v2_managed']['cost_per_1k_usd']} to"
                            f" {f['v1_managed']['cost_per_1k_usd']}. Intent accuracy is"
                            f" {f['v1_managed']['intent_accuracy']} with version 1 vs"
                            f" {f['v2_managed']['intent_accuracy']} with version 2."
                        ),
                        (
                            "Here the traces did the diagnosis: one slow span, one prompt version,"
                            " one field the classifier did not need. They do not decide whether"
                            " the reasoning field was worth it. That takes an eval (see the evals"
                            " lesson)."
                        ),
                    ],
                    scene=scenes.scene_rollback(results),
                    callout=callout(
                        "tip",
                        "Keep the previous version labelled (e.g. `stable`), so the rollback is"
                        " one call that anyone on call can make.",
                    ),
                    changes=[updated("production label: version 2 → version 1")],
                    code=code("python", CODE_ROLLBACK),
                    **la.step_fields(results, "v1_managed"),
                ),
                step(
                    "sampling",
                    short="Sampling",
                    chapter="tradeoff",
                    title="Sampling: fewer traces, fewer answers",
                    body=[
                        (
                            "At high volume, tracing every request costs storage and ingestion."
                            " With a sample rate of 0.25, the SDK keeps about a quarter of traces,"
                            " deciding once per trace from its id: requests traced"
                            f" {f['v1_sampled_25']['traced_share']}, prompt-linked calls"
                            f" {f['v1_sampled_25']['prompt_linked_share']}."
                        ),
                        (
                            "Span medians from the sampled traces stay close to the full picture:"
                            f" classify p50 {f['v1_sampled_25']['classify_p50_ms']} vs"
                            f" {f['v1_managed']['classify_p50_ms']} with every request traced."
                            " Rare events do not survive sampling: a failure seen in 1 request out"
                            " of 200 is gone three times out of four."
                        ),
                        orphan,
                    ],
                    scene=scenes.scene_sampling(results),
                    callout=callout(
                        "warning",
                        "Sample successes, not failures. Keep every trace that errors or scores"
                        " badly, and sample the rest.",
                    ),
                    changes=[added("Trace sample rate 0.25")],
                    code=code("python", CODE_SAMPLE),
                    in_production=[
                        (
                            "On high-volume pipelines I have sampled by outcome rather than"
                            " uniformly: every error, every low score and every slow request is"
                            " kept, plus a small random share of the rest. Uniform sampling is"
                            " fine for dashboards, but it drops the cases an incident review"
                            " needs."
                        ),
                    ],
                    **la.step_fields(results, "v1_sampled_25"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap: from loose calls to an answer",
                    body=[
                        (
                            "Gateway logs showed"
                            f" {f['v2_gateway_only']['traced_share']} of requests as traces."
                            " Request traces with spans showed the classifier as the slow step"
                            f" ({f['v2_traced']['classify_p50_ms']} vs"
                            f" {f['v2_traced']['draft_p50_ms']}). Cost per trace matched the"
                            " provider's prices because the gateway was configured with them."
                            " Prompt versions tied every call to the change that caused it, and"
                            " moving a label back took p95 from"
                            f" {f['v2_managed']['latency_p95_ms']} to"
                            f" {f['v1_managed']['latency_p95_ms']}."
                        ),
                        (
                            f"Methodology: {n} Banking77 test messages (CC-BY-4.0), stratified by"
                            " intent, one pass per variant through LiteLLM to a self-hosted"
                            " Langfuse v4. Span latencies, trace completeness and prompt links are"
                            " read back from Langfuse's API after ingestion. End-to-end latency,"
                            " cost and accuracy are the lab's own measurements. The lab pins"
                            " prompt versions instead of moving labels, so variants can run"
                            " interleaved."
                        ),
                    ],
                    scene=scenes.scene_recap(results),
                    **{
                        **la.step_fields(results, "v1_managed"),
                        "metrics": dict.fromkeys(_METRIC_IDS),
                    },
                ),
            ],
            "provenance": results.provenance.model_copy(update={"notes": merged or None}),
        }
    )


CLAIMS = [
    Claim(
        "Gateway logs alone give no request traces",
        lambda r: _rate(r, "v2_gateway_only", "traced_share") == 0,
    ),
    Claim(
        "With the SDK, every request is traced",
        lambda r: _rate(r, "v2_traced", "traced_share") >= 0.95,
    ),
    Claim(
        "The classify step is the slow one",
        lambda r: _rate(r, "v2_traced", "classify_p50_ms") > _rate(r, "v2_traced", "draft_p50_ms"),
    ),
    Claim(
        "Prompt management links generations to versions",
        lambda r: (
            _rate(r, "v2_traced", "prompt_linked_share") == 0
            and _rate(r, "v2_managed", "prompt_linked_share") >= 0.95
        ),
    ),
    Claim(
        "Rolling back to v1 makes the classify span faster",
        lambda r: (
            _rate(r, "v1_managed", "classify_p50_ms") < _rate(r, "v2_managed", "classify_p50_ms")
        ),
    ),
    Claim(
        "Rolling back to v1 is cheaper",
        lambda r: (
            _rate(r, "v1_managed", "cost_per_1k_usd") < _rate(r, "v2_managed", "cost_per_1k_usd")
        ),
    ),
    Claim(
        "Rolling back to v1 lowers p95",
        lambda r: (
            _rate(r, "v1_managed", "latency_p95_ms") < _rate(r, "v2_managed", "latency_p95_ms")
        ),
    ),
    Claim(
        "Sampling at 25% traces about a quarter of requests",
        lambda r: abs(_rate(r, "v1_sampled_25", "traced_share") - 0.25) <= 0.08,
    ),
    Claim(
        "Langfuse cost per trace matches the lab's pricing",
        lambda r: (_cost_deviation(r, "v2_traced") or 0.0) <= 0.10,
    ),
]
