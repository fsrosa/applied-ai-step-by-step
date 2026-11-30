---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Lesson `observability-langfuse`

Title (catalog): **Observability with Langfuse**. Track: Foundations. Level: intermediate. Reading time: 10 min.

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins; **Langfuse v4** server), `.planning/lesson-contract/spec.md`, `contract/src/lesson_contract/{models,authoring}.py`, `.planning/lab/spec.md` (§6.6 Langfuse), `.planning/infra/spec.md` (LiteLLM `langfuse_otel` callback, `traceparent` correlation), `.planning/lab-extensions/spec.md` (EXT ids), `.planning/infra-extensions/spec.md` (INF ids). Storyboard: `narrative.md`.

## 1. Summary & Goals

A two-step support-triage app classifies a banking customer message into one of 77 intents, then drafts a short reply. Both steps go through LiteLLM. After a prompt change, latency p95 and cost go up. The team has gateway logs: per-call records with model, tokens and cost, but no notion of a *request*, of which pipeline step was slow, or of which prompt version produced a call.

The lesson instruments the app with Langfuse step by step:
1. One **trace per request**, with spans for each pipeline step. The gateway's generations nest inside them via W3C `traceparent`.
2. **Cost per trace**, read back from Langfuse and cross-checked against the lab's own pricing.
3. **Prompt management**: both prompts move to Langfuse with versions, and every generation is tied to the prompt version that produced it.
4. **Finding the regression via traces**: filtering by prompt version shows the classifier span, under classifier prompt version 2, as the cause. The rollback is a label move, not a deploy.
5. **Sampling**: what you lose by tracing 25% of requests.

The problem it tells: **logs tell you something is slow; traces tell you which step, which prompt version, and what it costs**. Every observability number in the lesson is read back from Langfuse's public API after ingestion, so the lesson measures what the tool actually shows.

Honesty constraints:
- The lesson does **not** measure human "time to diagnose". Its proxies are measurable: whether a complete request trace exists, whether a generation is linked to a prompt version, and the span-level latency breakdown that points at the slow step.
- Span latencies come from Langfuse observations. End-to-end latency, cost and accuracy come from the lab's measurements (lab §5). Langfuse cost per trace is cross-checked against the lab's cost (claim C9).

## 2. Dataset

| Field | Value |
|---|---|
| Name | BANKING77 (Casanueva et al., 2020) |
| URL | https://huggingface.co/datasets/PolyAI/banking77 |
| License | **CC-BY-4.0** (HF card `license: cc-by-4.0`, verified 2026-11-30, `gated: false`) |
| Revision pin | `1846984189f2bc0ac51c6fc3a600fa9e1714e0c6` (`main`, verified 2026-11-30) |
| File | `data/test-00000-of-00001.parquet` (3,080 rows, exactly 40 per intent) |
| Columns | `text` (customer message, ~14 tokens mean), `label` (int 0–76; names in the card's `class_label`) |
| Subset string | `"test split, stratified by intent"` |
| Sample size | **n = 200** (`stratify=True` over 77 intents: 2–3 messages per intent, seeded prefix) |
| Redistributable | `True` (CC-BY-4.0 with attribution). Fixture: 10 rows + `ATTRIBUTION.md`. |

Quirks (pure normalisation in `dataset.py`):
- Label names come from the card (`'51': Refund_not_showing_up`, `'53': reverted_card_payment?`). The prompt shows the names as is. The parser matches case-insensitively, ignoring a trailing `?`. An unknown label counts as wrong, with no retry.
- Sample ids: the parquet has none, so `id = "test-<row index>"` (stable at the pinned revision).

Scene anchor: the first sampled row with label `card_arrival` (e.g. row 1, *"I still have not received my new card, I ordered over a week ago."*), chosen by selector from sampled records.

## 3. The app under observation

Pipeline per request (both LLM steps use role `classifier` / `drafter` → alias `chat-small` → `deepseek-v4.1-flash`, `temperature=0`, reasoning off per gateway deployment (INF-1, checked by EXT-1)):

1. **classify**: system prompt = classifier prompt (lists the 77 intents), user = message, `response_format={"type": "json_object"}`.
   - Version 1 asks for `{"intent": "<name>"}`.
   - Version 2, the regression, adds *"Before answering, explain your reasoning in two or three sentences in a `reasoning` field."* and asks for `{"reasoning": "...", "intent": "<name>"}`.
2. **validate** (no LLM): parse JSON, normalise the label, record `intent_correct` against the gold label.
3. **draft**: drafter prompt v1. *"Reply to the customer in at most 60 words. Detected intent: {{intent}}. Do not invent account details, amounts or policies; if action is needed, point to the in-app section or the support team."*

Output model `TriageOutput(intent: str | None, intent_correct: bool, reply: str | None, trace_id: str | None, sampled: bool | None, error: str | None)`.

## 4. Variants (one per measured step)

All variants run the same app code. They differ only in instrumentation and in which classifier prompt version they use.

| # | Variant id | Ver | Classifier prompt | Instrumentation |
|---|---|---|---|---|
| 1 | `v2_gateway_only` | 1 | v2, from code | **None in the app.** `tracing=TracingPolicy(mode="off")` (EXT-15): no lab span and no `traceparent`, so LiteLLM's callback writes each call as its own standalone trace (the incident-day state). |
| 2 | `v2_traced` | 1 | v2, from code | Lab root span per request plus `ctx.stage("classify")`, `ctx.stage("validate")` and `ctx.stage("draft")` (EXT-11), which are SDK v5 `start_as_current_observation` spans. Calls inside a stage carry that stage's `traceparent`, so the gateway's generations nest under `classify` and `draft`. Trace id is deterministic per sample (the runner's `create_trace_id(seed=f"{config_hash}:{sample_id}")`). Score `intent_correct` is attached to the trace. |
| 3 | (step 3 reuses `v2_traced`) | | | |
| 4 | `v2_managed` | 1 | v2, **fetched from Langfuse** (`get_prompt("banking77-intent-classifier", version=<v2>)`) | As #2, plus `ctx.chat(..., prompt=PromptRef)` (EXT-17) links each generation to the prompt version (mechanism per the Q1 spike). Tags `prompt:classifier@2`. |
| 5 | `v1_managed` | 1 | v1, fetched from Langfuse (`version=<v1>`) | As #4. This is the rollback. |
| 6 | `v1_sampled_25` | 1 | v1, fetched | As #5 with **trace sampling 0.25**: `tracing=TracingPolicy(sample_rate=0.25)` (EXT-15). The lab applies OTel's TraceIdRatio rule, the same rule as the SDK's `sample_rate` shown in the snippet, before the span exists. The decision is deterministic from the trace id. |
| 7 | (recap reuses `v1_managed`) | | | |

Why versions are pinned instead of labels: in production the app fetches `label="production"` and a rollback moves the label. The lab runs variants interleaved (lab §5.6), so a mutable label shared by concurrent variants would make runs depend on timing. The lab therefore pins versions, and the prose and snippet show the label workflow (`update_prompt(..., new_labels=["production"])`). `provenance.notes` states this.

`prepare` (version `1`), idempotent: `pctx.prompts.ensure(...)` (EXT-17) ensures prompts `banking77-intent-classifier` (v1, v2) and `banking77-reply-drafter` (v1) exist. A version is created only if the latest text differs. Prompt text hashes are part of each variant's `params`. Labels are set to `production` → classifier v2 (the incident state) and `stable` → v1. The resolved version numbers are stored in artifacts and handed to variants as resources. Prompt fetches use the SDK cache (default TTL); a cold fetch is part of the first sample's latency and shows up as a `prompt_fetch` stage. In fake and replay modes `InMemoryPromptRegistry` stands in, and the read-back metrics come from recorded enrichment fixtures.

## 5. Metrics (`MetricDef`s, chip order)

Two sources:
- **(lab)**: the lab's own measurement (lab §5): `wall_ms`, `CallRecord` usage and pricing, scores.
- **(read-back)**: the Langfuse public API after ingestion, via the enrichment hook (EXT-16, `GET /api/public/v2/observations?traceId=`). Per sample it stores `trace_complete: bool`, `span_ms: {classify, validate, draft}`, `generations: int`, `generations_prompt_linked: int`, `trace_cost_usd: float | None`.

| id | label | format | prec | unit | better | Source and computation |
|---|---|---|---|---|---|---|
| `latency_p50_ms` | Latency p50 | duration_ms | 0 | null | down | lab: `latency_p(50)` of `wall_ms` |
| `latency_p95_ms` | Latency p95 | duration_ms | 0 | null | down | lab: `latency_p(95)` (n = 200 ≥ 20) |
| `classify_p50_ms` | Classify span p50 | duration_ms | 0 | null | down | read-back: median `span_ms.classify` over samples with a complete trace. `null` when none (step 1: no spans exist). |
| `draft_p50_ms` | Draft span p50 | duration_ms | 0 | null | down | read-back: median `span_ms.draft`, same rule |
| `cost_per_1k_usd` | Cost / 1k requests | usd | 2 | null | down | lab: `cost_per_1k(roles=("classifier", "drafter"))` |
| `intent_accuracy` | Intent accuracy | percent | 0 | null | up | lab: `rate("intent_correct")` |
| `traced_share` | Requests traced | percent | 0 | null | up | read-back: share of requests whose trace exists with the root span, the 3 child spans and 2 generations carrying usage |
| `prompt_linked_share` | Prompt-linked calls | percent | 0 | null | up | read-back: Σ `generations_prompt_linked` / Σ LLM calls the lab made (`CallRecord` count). Unsampled or untraced calls count as unlinked. |

Eight metrics (the maximum). `trace_shape` identifies spans by stage name (`classify`, `validate`, `draft`) under whatever root the runner names (`<lesson>/<variant>`), so the tree checks do not depend on the root's name. Diagnostics: `trace_cost_usd` vs lab cost deviation, `orphan_generation_share` (gateway generations under a trace id whose app trace was not sampled; the lab sends flags `00` for those (EXT-15), so this shows whether LiteLLM honours the sampled bit; reported in step 6 prose, no claim), ingestion delay, cold prompt-fetch time, `cached_prompt_share`, mean classifier completion tokens per variant (quoted in prose).

## 6. Claims

| id | Prose statement | `holds(results)` |
|---|---|---|
| C1 | Gateway logs alone give no request traces | `v2_gateway_only.traced_share == 0` |
| C2 | With the SDK, every request is traced | `v2_traced.traced_share >= 0.95` |
| C3 | The classify step is the slow one | `v2_traced.classify_p50_ms > v2_traced.draft_p50_ms` |
| C4 | Prompt management links generations to versions | `v2_traced.prompt_linked_share == 0 and v2_managed.prompt_linked_share >= 0.95` |
| C5 | Rolling back to v1 makes the classify span faster | `v1_managed.classify_p50_ms < v2_managed.classify_p50_ms` |
| C6 | …and cheaper | `v1_managed.cost_per_1k_usd < v2_managed.cost_per_1k_usd` |
| C7 | …and lowers p95 | `v1_managed.latency_p95_ms < v2_managed.latency_p95_ms` |
| C8 | Sampling at 25% traces about a quarter of requests | `abs(v1_sampled_25.traced_share - 0.25) <= 0.08` |
| C9 | Langfuse cost per trace matches the lab's pricing | mean abs relative deviation of `trace_cost_usd` vs lab request cost ≤ 0.10 on `v2_traced` |

No claim on intent accuracy differences between v1 and v2: the prose quotes both values neutrally. No claim on tracing overhead: the prose quotes p50 for `v2_gateway_only` vs `v2_traced` neutrally, plus `lab report`'s CI note.

## 7. Cost estimate

Prices (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models`, 2026-11-30, `pricing.toml` version `2026-11-30-go`, USD per 1M tokens): `deepseek-v4.1-flash` input 0.15, cached 0.003, output 0.60. Costs are at list price (decisions: "Cost metric"); runs avoid Go's 2× windows. Langfuse read-back and prompt API calls cost nothing (self-hosted).

Token estimate per request: classify input ≈ 100 (instructions) + ~700 (77 intent names) + 15 (message) = 815. Classify output ≈ 12 (v1) or ≈ 90 (v2). Draft input ≈ 145, output ≈ 75.

| Variant | Requests | Input | Output | USD |
|---|---|---|---|---|
| `v2_gateway_only` | 200 | 192 k | 33 k | 0.049 |
| `v2_traced` | 200 | 192 k | 33 k | 0.049 |
| `v2_managed` | 200 | 192 k | 33 k | 0.049 |
| `v1_managed` | 200 | 192 k | 17 k | 0.039 |
| `v1_sampled_25` | 200 | 192 k | 17 k | 0.039 |
| **Total** | 1,000 | 0.96 M | 0.13 M | **≈ $0.22** |

**With the 1.5× safety factor: ≈ $0.34 < $0.50.** If Go prices rise or a run lands in a 2× window, n = 150 is the fallback (decisions: shrink n rather than switch models). The 77-name prefix is identical across requests, so DeepSeek's implicit cache should lower real input cost; `cached_prompt_share` reports it. There is no judge in this lesson.

## 8. Lesson-specific resources

- Langfuse (self-hosted v4, infra): tracing, prompt management, public API read-back. Prompts `banking77-intent-classifier` (v1, v2) and `banking77-reply-drafter` (v1); labels `production`, `stable`.
- LiteLLM `model_info` prices for `chat-small` already match `pricing.toml` (`deepseek-v4.1-flash` 1.2e-7 / 4.8e-7 / 2.4e-9 in `infra/litellm/config.yaml`). C9 still catches drift.
- No database or vector store.

## 9. Layered Architecture Plan (Inside-Out)

Package `lab/src/lab/lessons/observability_langfuse/`.

- **Layer 1 (pure)**:
  - `dataset.py`: parquet rows → `IntentSample(id, stratum=label_name, text, label)`, label normalisation.
  - `prompts.py`: prompt texts, `content_sha`, `compile`.
  - `parsing.py`: classifier output → intent.
  - `trace_shape.py`: `summarize_trace(observations) -> TraceSummary` (complete?, span durations, generation count, prompt-linked count, cost). Whether a sample was sampled comes from `SampleRecord.traced` (EXT-15), not from a lesson-local rule.
  - `scoring.py`, `metrics.py` (8 specs; read-back aggregators read the enrichment scores).
  - `narrative.py` (`build_lesson`, `CLAIMS`, scenes).
- **Layer 2**:
  - `app.py`: the triage pipeline. It only opens `ctx.stage(...)` blocks; whether they become spans is the variant's `TracingPolicy` (EXT-15).
  - `variants.py`: 5 variants.
  - `prepare.py`: idempotent prompt registration via `pctx.prompts` (EXT-17).
  - `enrich.py`: the `Enrichment` (EXT-16): per-sample read-back via `TraceReader.observations`, which polls until observations settle.
  - `__init__.py` `LESSON = LessonModule(id="observability-langfuse", roles=frozenset({"classifier", "drafter"}), dataset=SOURCE, default_sample=200, sample_seed=20261130, stratify=True, ..., enrichment=ENRICHMENT)`.
- **Layer 3** (framework-owned): `LangfuseTraceReader` (EXT-16, v2 observations endpoint; the v1 trace endpoint is disabled on the events-only v4 server) and `LangfusePromptRegistry` (EXT-17). Nothing lesson-local.
- **Layer 4**: registry entry; `models.toml` `[lessons.observability-langfuse.roles] classifier = "chat-small"`, `drafter = "chat-small"`.

## 10. Change requests

Contract: **none** (8 metrics, 7 steps, kinds `client`, `service`, `gateway`, `llm`, `observability`, `document`).

Lab framework (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-24 (OpenCode Go session header and quota stop; every live lesson);
  - EXT-1 (reasoning probe);
  - EXT-11 (`ctx.stage` spans carry the stage `traceparent`; replaces the `@observe` app spans);
  - EXT-15 (tracing policy off / on / sampled; replaces CR-L7 "app" mode and `PrepareContext.langfuse`);
  - EXT-16 (enrichment, `TraceReader`, E13, `lab enrich`; was CR-L8);
  - EXT-17 (`PromptRegistry`, `ctx.chat(prompt=)`, `LAB_TRACING_GENERATIONS`; replaces the lesson-local registry).
- **Conditional:** EXT-2 (`proxy.metadata` for the prompt reference), if the Q1 spike picks the native gateway link.
- **Already done or rejected:**
  - CR-L9: the SDK pin is already done (`langfuse>=5,<6`).
  - CR-L1: `pinned_sample_ids` is rejected; the anchor comes from a seeded selector over sampled records.
  - CR-L2 became EXT-1.

Infra (ids from `.planning/infra-extensions/spec.md`):
- INF-1: reasoning off.
- CR-I1 gateway prices: already done; `model_info` prices for every alias match `pricing.toml`.
- INF-7 (was CR-I2): a no-callbacks LiteLLM config, only if the Q1 spike fails.

## 11. Files Impacted

- **Create**: `lab/src/lab/lessons/observability_langfuse/{__init__,dataset,prompts,parsing,trace_shape,scoring,metrics,app,variants,prepare,enrich,narrative}.py`; `lab/tests/lessons/observability_langfuse/{test_dataset,test_parsing,test_trace_shape,test_metrics,test_app,test_prepare,test_narrative}.py`; fixtures: `datasets/observability-langfuse/{banking77_10.jsonl,ATTRIBUTION.md}`, `cassettes/observability-langfuse/*`, `results/observability-langfuse/{records,enrichment}/*.jsonl`, `langfuse/trace_*.json` (recorded real API responses for `trace_shape` tests).
- **Modify**: registry, `lab/config/models.toml` (lesson roles), `lab/datasets.lock.toml`, `lessons/observability-langfuse.json` (export), `lessons/catalog.json` (publish). Framework files (EXT-11, EXT-15, EXT-16, EXT-17) belong to `.planning/lab-extensions/`.

## 12. Testing & Verification Strategy

- **Unit (pure)**:
  - Label normalisation (`Refund_not_showing_up`, `reverted_card_payment?`, unknown → wrong).
  - Classifier parsing for v1 and v2 JSON.
  - `summarize_trace` on recorded Langfuse API responses: a complete trace; a trace with a missing `draft` span (incomplete); standalone gateway generations (incomplete, 0 spans); a generation with a prompt link vs without; cost sum.
  - Orphan detection: a gateway generation under the trace id of a sample with `traced = False` counts as an orphan.
  - Aggregators return `null` span p50s when no complete trace exists.
  - Claims pass on the recorded fixture and fail on a tampered copy.
- **Orchestration**:
  - `app.py` with `FakeGateway` + a recording tracer: span tree shape, each generation's `traceparent` names its stage span, and `traceparent` is absent when tracing is off and has flags `00` when unsampled.
  - `prepare` idempotence against `InMemoryPromptRegistry`: a second run creates no versions.
- **Integration (manual, needs infra)**: one live sample per variant. Check in the Langfuse UI that the tree matches `narrative.md`, that gateway generations nest, and that the prompt link is visible. Then run enrichment and confirm `traced_share` is 1 or 0 as expected.
- **Narrative**: `build_lesson` validates; E7 clean; payloads from records.
- **Live**: `lab doctor` (Langfuse auth, reasoning probe), `lab estimate` ≤ $0.33, full run (enrichment runs after each listed variant; `lab enrich observability-langfuse` re-runs it if ingestion lagged), `lab report` (ingestion delay, orphan share, cost deviation), `lab export`.

## 13. Resolved questions (wave 2 review)

1. **Q1 Prompt linking** (decisions):
   - Run a 1-hour spike first. Prefer LiteLLM-created generations linked to prompt versions (`ctx.chat(prompt=)` sent as `proxy.metadata`, EXT-2/EXT-17).
   - If the spike fails, the lab creates the generations (`LAB_TRACING_GENERATIONS=lab`, EXT-17) with the gateway callback off for that run (INF-7: `make litellm-no-callbacks`, then `make litellm-default`).
   - Either way, `prompt_linked_share` measures the native Langfuse link, and `provenance.notes` names the mode. This is the only lesson-level unknown, and it is settled by the spike.
2. **Q2 Read-back endpoint:** `GET /api/public/v2/observations?traceId=` (EXT-16). The v1 trace endpoint is disabled on the events-only v4 server. Infra pre-flight confirms that `promptName`/`promptVersion` and cost appear per observation.
3. **Q3 Per-variant `sample_rate`:** EXT-15 decides sampling in the lab with the SDK's rule, so no second SDK client is needed. The snippet shows `sample_rate=0.25`, and the prose says the lab applied the same rule.
4. **Q4 Gateway and sampled flag:** report `orphan_generation_share` in step 6 prose, without a claim.
5. **Q5 Regression realism:** decisions. If accuracy rises with v2, the tradeoff framing is fine; the prose stays neutral on accuracy.
