# Narrative: Observability with Langfuse

Storyboard for `narrative.py::build_lesson`. Conventions as in lesson 1:

- `{v.m}` is `lab.authoring.fmt_metric(results, v, m)`.
- `{diag.v.key}` is a diagnostic or a pure computation over `results.variants[v].records` and their enrichment scores, formatted with `lab.authoring.fmt_diag` (EXT-19).
- `{ex.v.<selector>}` is a truncated real payload.
- `{n}` is the sample size.

No number below is a result. Qualitative verbs only where claims C1–C9 back them.

## Lesson header

- **id** `observability-langfuse`, **title** "Observability with Langfuse", **level** intermediate, **minutes** 10.
- **summary**: "A prompt change made a two-step support app slower and pricier. Traces, cost per trace and prompt versions in Langfuse show which step and which version, and the fix is a label move."
- **layout** 6 cols × 3 rows.
- **metrics**: Latency p50, Latency p95, Classify span p50, Draft span p50, Cost / 1k requests, Intent accuracy, Requests traced, Prompt-linked calls.
- **goals**:
  1. "What gateway logs can and cannot tell you" → `incident`
  2. "One trace per request, one span per step" → `request-traces`
  3. "Cost per trace, checked against your own pricing" → `cost-per-trace`
  4. "Tying every LLM call to a prompt version" → `prompt-versions`
  5. "Rolling back a prompt without a deploy" → `rollback`
  6. "What sampling costs you" → `sampling`

## Shared scene vocabulary (grid 6 × 3)

| id | kind | label | cell | notes |
|---|---|---|---|---|
| `query` | client | Customer message | 0,1 | sublabel `Banking77` |
| `app` | service | Triage app | 1,1 | sublabel `classify → draft` |
| `gateway` | gateway | LiteLLM | 3,1 | |
| `llm` | llm | LLM | 5,1 | sublabel `via OpenCode` |
| `langfuse` | observability | Langfuse | 3,0 | sublabel `self-hosted v4` |
| `trace` | document | Trace view | 5,0 | enters in step 2; badges carry span timings |
| `prompt` | document | Classifier prompt | 1,0 | enters in step 4; sublabel `version 2` / `version 1` |
| `codeprompt` | document | Prompt in code | 1,2 | steps 1–3 (muted in 3); exits in step 4 |

Links: `query-app` (both); `app-gateway` (both); `gateway-llm` (both); `gateway-langfuse` (dashed, arrow end, label `callback`); `app-langfuse` (dashed, end, label `spans (OTel)`, from step 2); `langfuse-trace` (end, from step 2); `prompt-app` (end, label `get_prompt`, from step 4); `prompt-langfuse` (none arrow, label `managed in`, from step 4); `codeprompt-app` (end, label `hard-coded`, steps 1–3).

Flows reuse the same skeleton: 0 `msg` query→app (payload = the anchor message); 1 `classify` app→gateway→llm request (label `classify`); 2 `intent` llm→gateway→app response (payload = recorded classifier output, truncated; for v2 it shows the `reasoning` field); 3 `draft` app→gateway→llm request; 4 `reply` llm→gateway→app response; 5 `reply-out` app→query response (payload = recorded reply, truncated); telemetry flows are `event` kind at order 6.

---

## Step 1 — `incident`

- **short** "Incident" · **chapter** problem · **variant** `v2_gateway_only`
- **title** "p95 went up after a prompt change. Which step, which change?"
- **body**
  1. "A support app classifies each customer message into one of 77 banking intents, then drafts a short reply. Both steps call a small model through LiteLLM. After Tuesday's release, latency p95 is **{v2_gateway_only.latency_p95_ms}** and cost is {v2_gateway_only.cost_per_1k_usd} per 1,000 requests."
  2. "The gateway does log every call to Langfuse: model, tokens, cost. But each call arrives as its own trace. Nothing groups the two calls of one request, nothing says which call was the classifier, and nothing records which prompt produced it. Requests traced: **{v2_gateway_only.traced_share}**."
- **callout** insight: "Per-call logs answer \"what did the model do?\". Debugging needs \"what did my request do?\"."
- **changes**: add "Classifier prompt v2 released (in code)"; add "Gateway callback logs each call separately"
- **code**: none.
- **in_production**: none.
- **metrics expected**: span chips `—` (no spans exist); traced 0% (C1); prompt-linked 0%.
- **scene**: all base entities; `codeprompt` (1,2, label `Prompt in code`, sublabel `classifier v2`, status warning). `app` status warning, badge `p95 {v2_gateway_only.latency_p95_ms}` (bad). `langfuse` badge `{diag.v2_gateway_only.loose_traces} loose calls` (warning), where the count is computed from enrichment (standalone gateway traces found). No `app-langfuse` link. Flows: skeleton 0–5, plus order 6 `log` gateway→langfuse event, label `1 trace per call`.

## Step 2 — `request-traces`

- **short** "Traces & spans" · **chapter** technique · **variant** `v2_traced`
- **title** "One trace per request, one span per step"
- **body**
  1. "Wrap the request handler and each pipeline step with the Langfuse SDK's `@observe`. The result is a root span `triage` with children `classify`, `validate` and `draft`. The SDK is OpenTelemetry-based, so the gateway receives a `traceparent` header and its generations nest under the step that made them, with model, tokens and cost attached."
  2. "Requests traced: **{v2_traced.traced_share}**. The trace view now splits the time: classify span p50 **{v2_traced.classify_p50_ms}**, draft span p50 {v2_traced.draft_p50_ms}. The slow step is the classifier."
  3. "End-to-end p50 is {v2_traced.latency_p50_ms}, vs {v2_gateway_only.latency_p50_ms} without app spans. Spans are exported in the background, off the request path."
- **callout** tip: "Give the trace a stable id you can log next to your own request id. Every log line, support ticket and eval result can then point to one trace."
- **changes**: add "@observe on handler and each step"; add "traceparent sent to the gateway"; add "Score intent_correct on each trace"
- **code** (python, ~22 lines):
  ```python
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
  ```
- **in_production**:
  1. "On LLM services I have run, the trace boundary is the request handler or the workflow step, not the model call. Retrieval, tool calls, validation and retries each get a span, because that is where incidents hide. The model calls are usually the best-instrumented part already."
  2. "Propagating trace context through the gateway is worth the setup. Without it there are two disconnected views of the same request, and nobody can join them during an incident."
- **metrics expected**: traced ≈ 100% (C2); classify > draft (C3); p50 ≈ step 1 (neutral).
- **scene**: `app-langfuse` link appears (dashed, `spans (OTel)`); `trace` enters (5,0, active, badges `classify {v2_traced.classify_p50_ms}` (warning), `draft {v2_traced.draft_p50_ms}` (neutral)). `langfuse` badge `{v2_traced.traced_share} traced` (good). Flows: skeleton 0–5; order 6 `spans` app→langfuse event, label `trace triage`; order 6 `gen` gateway→langfuse event, label `nested generations`; order 7 `view` langfuse→trace event.

## Step 3 — `cost-per-trace`

- **short** "Cost per trace" · **chapter** technique · **variant** `v2_traced` (same measurement as step 2)
- **title** "Cost per trace, split by step"
- **body**
  1. "Each nested generation carries the gateway's cost, so Langfuse sums it per trace. Langfuse's cost per trace matched the lab's own price table within {diag.v2_traced.cost_deviation} on average. That only holds because the gateway is configured with the provider's real prices; without them, the trace shows a cost of zero."
  2. "Split by span, the classifier accounts for {diag.v2_traced.classify_cost_share} of each request's cost. Its completions average {diag.v2_traced.classify_completion_tokens} tokens for a label that needs about a dozen."
- **callout** warning: "Langfuse reports whatever cost the gateway sends. Check it against your provider's price list once, and again whenever prices change."
- **changes**: add "Cost per trace and per span in the trace view"
- **code** (yaml, ~10 lines): the LiteLLM `model_info` block with `input_cost_per_token` / `output_cost_per_token` for the `chat-small` alias, and a comment that the values come from the provider's price list. The values are interpolated from `pricing.toml` at export, not typed.
- **metrics expected**: identical to step 2 (same variant); the new numbers are diagnostics in prose.
- **scene**: as step 2; `trace` badges `cost/trace {diag.v2_traced.mean_trace_cost}` (info) and `classify {diag.v2_traced.classify_cost_share}` (warning); `codeprompt` muted. Flows: only order 0 `view` langfuse→trace event, label `cost per trace`.

## Step 4 — `prompt-versions`

- **short** "Prompt versions" · **chapter** technique · **variant** `v2_managed`
- **title** "Every LLM call tied to the prompt version that produced it"
- **body**
  1. "Move both prompts into Langfuse prompt management. The classifier has two versions: version 1 asks for `{\"intent\": ...}`, version 2 asks for a short `reasoning` field before the intent. The app fetches the prompt at runtime (the SDK caches it), and each generation is linked to the version it used."
  2. "Prompt-linked calls: **{v2_managed.prompt_linked_share}**. Filtering traces by `banking77-intent-classifier` version 2 shows the pattern: classify span p50 {v2_managed.classify_p50_ms}, and a reasoning paragraph on every call: *{ex.v2_managed.reasoning}*."
- **callout** insight: "A prompt is code that ships without a build. Versioning it in the same place you trace it turns \"what changed?\" into a filter."
- **changes**: add "Prompts managed in Langfuse (classifier v1, v2)"; add "Generations linked to prompt version"; remove "Prompt hard-coded in the app"
- **code** (python, ~16 lines):
  ```python
  lf = get_client()
  prompt = lf.get_prompt("banking77-intent-classifier", label="production")
  messages = [{"role": "system", "content": prompt.compile(intents=INTENTS)},
              {"role": "user", "content": message}]
  # the generation for this call is linked to prompt.name / prompt.version
  ```
  Caption: "In production the app fetches the `production` label. The lab pins version numbers so variants can run side by side."
- **in_production**:
  1. "In systems I have worked on, prompts live in a registry with versions and labels, and every model call records the prompt version next to the model id. When quality or cost moves, the first query is always \"which version was live?\". Without that link, answering it means reading deploy logs."
- **metrics expected**: prompt-linked ≈ 100% (C4); other chips ≈ step 2.
- **scene**: `codeprompt` exits; `prompt` enters (1,0, label `Classifier prompt`, sublabel `version 2`, status warning, badge `production` (neutral)). Links `prompt-app` and `prompt-langfuse` appear. `trace` badges `classify {v2_managed.classify_p50_ms}` (warning), `prompt v2` (neutral). Flows: order 0 `fetch` prompt→app response, label `get_prompt (cached)`. Flows may travel a link in either direction (contract L9). Then the skeleton at orders 1–6, and the telemetry events at order 7.

## Step 5 — `rollback`

- **short** "Rollback" · **chapter** technique · **variant** `v1_managed`
- **title** "Roll back by moving a label, not by deploying"
- **body**
  1. "Point the `production` label back at version 1. The app picks it up on the next cache refresh, with no build and no deploy."
  2. "Classify span p50 goes from {v2_managed.classify_p50_ms} to **{v1_managed.classify_p50_ms}**, latency p95 from {v2_managed.latency_p95_ms} to {v1_managed.latency_p95_ms}, cost per 1,000 requests from {v2_managed.cost_per_1k_usd} to {v1_managed.cost_per_1k_usd}. Intent accuracy is {v1_managed.intent_accuracy} with version 1 vs {v2_managed.intent_accuracy} with version 2."
  3. "Here the traces did the diagnosis: one slow span, one prompt version, one field the classifier did not need. They do not decide whether the reasoning field was worth it. That takes an eval (see the evals lesson)."
- **callout** tip: "Keep the previous version labelled (e.g. `stable`), so the rollback is one call that anyone on call can make."
- **changes**: update "production label: version 2 → version 1"
- **code** (python, ~6 lines): `lf.update_prompt(name="banking77-intent-classifier", version=1, new_labels=["production"])` (method name verified against SDK v5 in todo).
- **metrics expected**: classify ↓ (C5), cost ↓ (C6), p95 ↓ (C7); accuracy neutral.
- **scene**: `prompt` sublabel `version 1`, status active, badge `production` (good). `trace` badges `classify {v1_managed.classify_p50_ms}` (good), `prompt v1` (neutral). `app` status idle (incident over). Flows as step 4.

## Step 6 — `sampling`

- **short** "Sampling" · **chapter** tradeoff · **variant** `v1_sampled_25`
- **title** "Sampling: fewer traces, fewer answers"
- **body**
  1. "At high volume, tracing every request costs storage and ingestion. With a sample rate of 0.25, the SDK keeps about a quarter of traces, deciding once per trace from its id: requests traced {v1_sampled_25.traced_share}, prompt-linked calls {v1_sampled_25.prompt_linked_share}."
  2. "Span medians from the sampled traces stay close to the full picture: classify p50 {v1_sampled_25.classify_p50_ms} vs {v1_managed.classify_p50_ms} with every request traced. Rare events do not survive sampling: a failure seen in 1 request out of 200 is gone three times out of four."
  3. "{diag.v1_sampled_25.orphan_sentence}"

  Note for implementers: paragraph 3 is chosen in `build_lesson` from the measured `orphan_generation_share`. If it is > 0: "The gateway still logged {x} of unsampled calls as standalone generations: it does not follow the app's sampling decision, so its data has to be sampled separately." If it is 0: "The gateway followed the app's sampling decision: unsampled requests left no trace at all."
- **callout** warning: "Sample successes, not failures. Keep every trace that errors or scores badly, and sample the rest."
- **changes**: add "Trace sample rate 0.25"
- **code** (python, ~4 lines): `Langfuse(sample_rate=0.25)` plus a comment naming the environment variable `LANGFUSE_SAMPLE_RATE`.
- **in_production**:
  1. "On high-volume pipelines I have sampled by outcome rather than uniformly: every error, every low score and every slow request is kept, plus a small random share of the rest. Uniform sampling is fine for dashboards, but it drops the cases an incident review needs."
- **metrics expected**: traced ≈ 25% (C8); span p50s ≈ step 5 (neutral); latency and cost ≈ step 5.
- **scene**: as step 5; `langfuse` badge `{v1_sampled_25.traced_share} traced` (warning); `app-langfuse` link label `spans (25%)`. Telemetry flow at order 6, `spans` app→langfuse event, label `sampled 1 in 4`.

## Step 7 — `recap`

- **short** "Recap" · **chapter** recap · **variant** `v1_managed`
- **title** "Recap: from loose calls to an answer"
- **body**
  1. "Gateway logs showed {v2_gateway_only.traced_share} of requests as traces. Request traces with spans showed the classifier as the slow step ({v2_traced.classify_p50_ms} vs {v2_traced.draft_p50_ms}). Cost per trace matched the provider's prices because the gateway was configured with them. Prompt versions tied every call to the change that caused it, and moving a label back took p95 from {v2_managed.latency_p95_ms} to {v1_managed.latency_p95_ms}."
  2. "Methodology: {n} Banking77 test messages (CC-BY-4.0), stratified by intent, one pass per variant through LiteLLM to a self-hosted Langfuse v4. Span latencies, trace completeness and prompt links are read back from Langfuse's API after ingestion. End-to-end latency, cost and accuracy are the lab's own measurements. The lab pins prompt versions instead of moving labels, so variants can run interleaved."
- **scene**: step 5's layout, all idle except `langfuse` and `trace` (active). One flow at order 0: `msg` query→app.

---

## Step / variant summary

| Step | Chapter | Variant | Expected movement (hypothesis) |
|---|---|---|---|
| incident | problem | v2_gateway_only | span chips `—`, traced 0% |
| request-traces | technique | v2_traced | traced ≈ 100%, classify ≫ draft |
| cost-per-trace | technique | v2_traced | unchanged chips; cost split in prose |
| prompt-versions | technique | v2_managed | prompt-linked ≈ 100% |
| rollback | technique | v1_managed | classify ↓, p95 ↓, cost ↓ |
| sampling | tradeoff | v1_sampled_25 | traced ≈ 25% |
| recap | recap | v1_managed | — |

`trace_url` per step: the representative sample's trace (the lab's `traces.trace_url`, null until a public HTTPS Langfuse exists, decisions). Sampled-out samples have `traced = False` (EXT-15), so the representative sample is chosen among traced ones.

`provenance.models`: `classifier` and `drafter` → `deepseek-v4.1-flash`. `provenance.datasets`: BANKING77 (CC-BY-4.0, pinned revision, `"test split, stratified by intent"`, 200). `provenance.notes` (computed): Langfuse server and SDK versions, pricing version ("costs at OpenCode Go list prices"), the version-pinning note, that sampling used the SDK's TraceIdRatio rule applied by the lab (EXT-15), the prompt-link mechanism (gateway or lab generations, spec Q1), that the lab built the same span tree with its own stage spans (the root is named `<lesson>/<variant>`, not `triage`), and the mean ingestion delay.
