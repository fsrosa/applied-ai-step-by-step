---
state: confirmed
complexity: complex
ticket: N/A
branch: main
---

# Specification: Lab framework extensions for lessons 1–9

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins on conflict, including "Lesson-plan decisions (wave 2)"), the implemented lab in `lab/src/lab/` (verified 2026-11-30), and the nine lesson plans in `.planning/lesson-*/`. Review record: `.planning/review-wave2.md`.

## 1. Summary & Goals

The nine lesson plans raised about 45 change requests under three overlapping numbering schemes: `CR-L*` (lessons 1–5 and 9), `LCR-*` (lessons 6–8, in `lesson-production-gateway/lab-change-requests.md`) and `L*`. This plan replaces all of them with one deduplicated list, **EXT-1 … EXT-24**. EXT-24 comes from the provider switch to OpenCode Go recorded in decisions on 2026-11-30, not from a lesson. Each entry is checked against the code as built, and every lesson plan now cites EXT ids only.

Rules for every extension:
- Additive. Existing lessons (`demo`) and existing tests keep passing unchanged, and every new field has a default that reproduces today's behaviour.
- Anything that changes a measurement is part of `RunConfig` (so it changes the config hash and invalidates the cache), and nothing that only changes presentation is.
- New ports get an in-memory or fake adapter, so `lab run --fake` and `--offline` replay never need the network.
- No contract change. Schema v1 fits every lesson.

"Blocking" means the lesson cannot be implemented as planned without the extension. The implementation order in `todo.md` follows the lesson order, so a lesson's blocking extensions land before that lesson starts.

## 2. Extension list

| EXT | Title | Lessons | Blocking for | Replaces |
|---|---|---|---|---|
| EXT-1 | Reasoning-off aliases and the doctor reasoning probe | all live lessons | 1–9 | CR-L2 (L1, L4, L5), LCR (L8 §7.3 gate) |
| EXT-2 | Proxy-level request parameters | 5, 8 | 8 (5 if the prompt-link spike succeeds) | implicit in LCR-1/LCR-2, L5 Q1 |
| EXT-3 | Gateway expectations (narrow E11/E12 exception, cache-hit pricing, disclosure) | 8 | 8 | LCR-1 |
| EXT-4 | Gateway errors as data (`ctx.try_chat`) | 8 | 8 | LCR-2 |
| EXT-5 | Composite datasets, per-variant strata, per-stratum sample sizes, polite HTTP fetch | 8, 9 | 8, 9 | LCR-3, CR-L13 (L9) |
| EXT-6 | Derived slice results | 7 | 7 | LCR-4 |
| EXT-7 | Lesson lifespan (run-scoped resources) | 6, 7 | 6, 7 | LCR-5 |
| EXT-8 | `PrepareContext` additions (clock, reranker, dataset files, Postgres URL) | 1, 2, 3, 6, 9 | 1, 2, 3, 6, 9 | CR-L13 (second split), part of CR-L1 (L3) |
| EXT-9 | Prepare spend in the pre-run estimate | 1, 2, 9 | — | new (review finding) |
| EXT-10 | Cached-prompt tokens in estimates | 6, 7 | 6 | new (review finding) |
| EXT-11 | Stage timings and span scoping (`ctx.stage`) | 2, 5, 7, 9 | 2, 5, 7 | CR-L2 (L2), CR-L2 (L9), CR-L7 (L5, "app" spans), LCR-6 |
| EXT-12 | Unmeasured blocks for judges (`ctx.unmeasured`) | 2, 9 | 2, 9 | CR-L3 (L2, L9) |
| EXT-13 | Exact vector search | 2, 3, 9 | 2, 3, 9 | CR-L7 (L2, L3, L9) |
| EXT-14 | Document conversion port, conversion cache and `lab convert` | 3, 9 | 3, 9 | CR-L6 (L3, L9), CR-L10 (L3), CR-L12 (L3, L9) |
| EXT-15 | Per-variant tracing policy (off / on / sampled) | 5 | 5 | CR-L7 (L5) |
| EXT-16 | Post-run enrichment hook and `TraceReader` port (E13) | 5 | 5 | CR-L8 (L5) |
| EXT-17 | `PromptRegistry` port | 5 | 5 | lesson-local registry in L5 §9 |
| EXT-18 | Shared retrieval derivers (`lab/src/lab/retrieval/`) | 2, 3, 9 | — | CR-L5 (L2, L3, L9) |
| EXT-19 | Prose helpers for diagnostics, params and noisy differences | 2, 4, 6, 7, 8, 9 | — | LCR-8 |
| EXT-20 | Extra source digests | 7, 8 (all benefit) | — | LCR-9 |
| EXT-21 | Optional dependency extras | 2–9 | 2–9 (each lesson needs only its extras) | CR-L4 (L4), LCR-11 |
| EXT-22 | `GatewayEmbeddings` for Ragas (conditional) | 2, 9 | only if the pinned Ragas answer metric needs embeddings | CR-L4 (L2, L9) |
| EXT-23 | Non-streaming requests (contingency) | 8 | only if lesson 8 pre-flight V4 fails | LCR-12 |
| EXT-24 | OpenCode Go request requirements: session header, quota stop, 2× windows | all live lessons | 1–9 | new (decisions: "Provider is OpenCode Go") |

### 2.1 Rejected or already satisfied requests

| Request | Decision | Why |
|---|---|---|
| CR-L1 `pinned_sample_ids` (L1, L4, L5) | rejected | Scenes quote exemplars chosen by seeded selectors over the sampled records. A pinned id would sit outside the round-robin prefix and break the property that `--sample n` is a prefix of the full run. |
| CR-L3 strict-schema probe (L1) | no change | `lab doctor` already probes `json_schema` strict; the lesson only reads its result. Whether the probe tests enforcement (an enum violation) is checked in the lesson 1 pre-flight. |
| CR-L1 variant-scoped prepare + `PrepareReport` (L3, L9) | rejected | One lesson-level `prepare` builds every index. Each variant's output carries the facts the prose needs (ingest ms/page from the conversion cache, chunk counts, thresholds), so they reach `build_lesson` through `VariantResult.records` and are measurable from records. No new result channel. |
| CR-L10 `lab prepare <lesson>` (L3) | replaced by EXT-14's `lab convert` | Only Docling conversion needs the `ocr` profile. Running all of `prepare` under `make ocr-up` would fail in lesson 9, which needs TEI for calibration. |
| CR-L12 `static_models` (L3, L9) | merged into EXT-14 | The converter reports its own engine and version, recorded with each conversion; provenance reads it from there. |
| CR-L6 count scores (L4) | no change | `ScoreValue = float | bool | None`; ints round-trip as floats. A test is added in lesson 4, not an API. |
| CR-L5 DeepEval adapter location (L4) | lesson-local | One lesson uses DeepEval. |
| CR-L8 rerank scores and transparent batching (L2, L9) | rejected | `RerankResult` already carries scores. Batch size is an infra limit (TEI `--max-client-batch-size`, raised to 128 in `.planning/infra-extensions/`), not an adapter concern. Thresholds in lesson 9 are calibrated on the same score scale, so sigmoid or raw makes no difference. |
| CR-L9 `fmt_value` (L2) | rejected | `lesson_contract.authoring.format_value(value, MetricDef)` exists. |
| CR-L11 paired deltas in `lab report` (L2, L9) | rejected | `overlapping_steps` already flags noisy adjacent comparisons from the per-variant intervals, which is conservative for paired data. Prose uses `differs` (EXT-19). |
| CR-L9 Langfuse SDK v5 (L5) | already done | `lab/pyproject.toml` pins `langfuse>=5,<6`. |
| CR-I1 gateway prices (L5) | already done | `infra/litellm/config.yaml` carries `model_info` prices for every alias, matching `lab/config/pricing.toml`. |
| LCR-6 tool latency in `ToolMeter` | merged into EXT-11 | Tool timing is a stage (`tool`), recorded by `ToolMeteringCallback`. |
| LCR-7 ordered sequential execution (L8) | rejected | `lab run --concurrency 1` already exists and is part of `RunConfig`. Lesson 8 runs its traffic variants (including `exact_cache`) in a separate invocation at `--concurrency 1`. Hit counts are order-independent (hits = requests − distinct prompts), and claim C6 fails the export if concurrency ever produces a double miss. |
| LCR-10 GitHub dataset source (L6, L7) | rejected | `HttpFiles` already downloads any HTTPS URL at a pinned revision and locks sha256. Raw URLs at a commit (`https://raw.githubusercontent.com/<org>/<repo>/<sha>/<path>`) pin the content. The lesson plans record the SPDX id from the GitHub license API by hand. Zip reading and the τ-bench AST parse are lesson loader code. |
| LCR-13 per-lesson role overrides (L8) | config only | `[lessons.<id>.roles]` exists. Lesson 8 declares one role per alias (`generator`, `broken`, `slow`, `guard`), so no per-request alias override is needed. |

## 3. Extension specifications

Signatures name the files they change. "Tests" lists the tests the implementation must add, named for the behaviour.

### EXT-1 Reasoning-off aliases and the doctor reasoning probe (blocking: all live lessons)

**Rationale.** Decisions: reasoning is off for every measured call. `Usage.reasoning_tokens` already exists (`lab/src/lab/domain/types.py`), but nothing turns reasoning off and `lab doctor` does not check it. Uncontrolled reasoning breaks estimates, latency comparisons and lesson 8's fallback answers at `max_tokens=120`.

**Design.** Reasoning is switched off **in the gateway**, per deployment (`litellm_params`, see `.planning/infra-extensions/` INF-1; the working tree already sets `reasoning_effort: none` on every OpenCode chat deployment, per decisions "Reasoning off"). The gateway setting then also applies to LiteLLM fallbacks: a lab-side extra sent to `demo-broken-primary` would be forwarded unchanged to the backup on OpenRouter (`google/gemini-3.1-flash-lite`), which may need a different parameter. The lab declares the expectation and checks it:
- `AliasConfig.reasoning: Literal["off", "unchecked"] = "unchecked"` (`lab/src/lab/domain/config.py`), set to `"off"` for `chat-small`, `chat-small-backup`, `chat-resilient`, `demo-*`, `judge` and `chat-large` in `lab/config/models.toml`.
- `AliasConfig.extra: dict[str, JSON] = {}`: lab-side request extras, used only if a provider parameter cannot be set in the gateway. Merged into `ChatRequest.extra` by `RunContext.chat`; a key set by both the alias and the request is a `ConfigError`. Part of `RunConfig` (new field `alias_extras: dict[str, dict[str, JSON]]`).
- `lab doctor`: for each alias with `reasoning = "off"`, one minimal call ("Reply with OK.", `max_tokens=16`) must report `reasoning_tokens == 0`. Otherwise the check fails with the alias and the token count.
- `variant_diagnostics` adds `reasoning_tokens_per_call` (mean over measured calls). `lab report` warns when it is > 0 for an alias declared `"off"`.

**Tests.** `test_doctor_fails_when_a_reasoning_off_alias_reports_reasoning_tokens`; `test_alias_extras_are_merged_into_every_request_for_that_alias`; `test_alias_and_request_setting_the_same_extra_is_a_config_error`; `test_alias_extras_change_the_config_hash`; `test_report_warns_on_reasoning_tokens_for_an_off_alias`.

### EXT-2 Proxy-level request parameters (blocking: 8; 5 if its spike picks the native prompt link)

**Rationale.** `LiteLLMGateway` sends `ChatRequest.extra` as a literal `"extra_body"` key (`lab/src/lab/adapters/litellm_gateway.py:167-168`). LiteLLM forwards `extra_body` to the **provider**. The proxy reads its own features from **top-level** body keys: `cache`, `disable_fallbacks`, `guardrails`, `metadata`, `tags`. As built, lesson 8's cache opt-in, fallback switch and guardrail opt-in would never reach the router. This is silent wrong behaviour: the cache step would measure 0 hits and blame the traffic.

**API.**
- `ChatRequest.proxy: dict[str, JSON] = {}` (`domain/types.py`), sent as top-level keys by `LiteLLMGateway._chat_payload`. Keys are limited to `PROXY_KEYS = frozenset({"cache", "disable_fallbacks", "guardrails", "metadata", "tags"})`; anything else is a `ValueError` at request construction.
- `RunContext.chat(..., proxy: Mapping[str, JSON] | None = None)`; also on `try_chat` (EXT-4) and `GatewayChatModel` (`model_kwargs={"proxy": ...}`).
- `request_hash` includes `proxy`, so cassettes distinguish a cached request from an uncached one.
- `FakeGateway` and `ReplayGateway` accept and ignore `proxy`, except that `FakeGateway` honours `cache` and `guardrails` scripting (`FakeReply.cache_hit`, `FakeReply.error`).

**Tests.** `test_proxy_params_are_sent_at_the_top_level_and_extras_inside_extra_body` (respx body assertion); `test_unknown_proxy_key_is_rejected`; `test_proxy_params_change_the_request_hash`.

### EXT-3 Gateway expectations (blocking: 8)

**Rationale.** `FnVariant.gateway_features: frozenset[{"fallback","cache"}]` (`lesson_api.py:147`) downgrades E11/E12 for the whole variant (`domain/verification.py:142-176`). Verified gaps:
1. `"fallback"` accepts a response from **any** model.
2. A cache hit is priced from its echoed `usage` (`MeteredGateway._complete` prices every result), so the cache step would show no saving.
3. Nothing stops a lesson 1–7 alias from declaring features.
4. Provenance already lists every served upstream (`domain/provenance.py:models_used`), but nothing discloses that the numbers come from deliberately broken aliases.

**API** (replaces `gateway_features`; `gateway_features` stays as a deprecated alias that maps `{"fallback"}` to `fallback_to=<all demo fallbacks>`, used by no lesson):

```python
@dataclass(frozen=True)
class GatewayExpectations:                      # lab/src/lab/lesson_api.py
    fallback_to: frozenset[str] = frozenset()   # aliases whose upstream may serve this variant
    cache: bool = False                         # this variant opts into the gateway cache
    errors_as_data: bool = False                # EXT-4
    note: str = ""                              # disclosure appended to provenance.notes

@dataclass(frozen=True)
class FnVariant:
    ...
    gateway: GatewayExpectations = GatewayExpectations()
```

Rules:
- **Scope.** `models.toml` gains `[gateway_demo] aliases = ["chat-resilient", "demo-broken-primary", "demo-slow-primary"]`. A variant with non-default expectations must only send **requests with expectations** to those aliases. `RunContext.chat(..., expect=True)` marks a call as covered (default `False`), and a covered call to any other alias raises `ConfigError` at call time. Uncovered calls, such as lesson 8's classifier on `chat-small`, keep full E11/E12 strictness inside the same variant. The check is per call: `CallRecord.covered: bool`.
- **E11.** A covered call whose served model ≠ the alias's resolved upstream passes only if the served model equals the resolved upstream of an alias in `fallback_to` **and** `CallRecord.attempted_fallbacks ≥ 1`. Any other mismatch is a blocking E11.
- **E12.** A covered cache hit passes only if `cache=True` and the request carried `proxy.cache.namespace == f"lab-{config_hash}"`. The lab sets that namespace itself when `cache=True` and the variant passes `proxy={"cache": {"use-cache": True}}`. A variant-supplied namespace is an error.
- **Pricing.** A call with `cache_hit=True` is priced at **US$ 0** in the ledger and in `cost_per_1k`. Its echoed usage stays on the `CallRecord` for diagnostics. Fallback calls are already priced by the served model (`MeteredGateway` prices `result.upstream_model`); a test pins that.
- **Capture.** `ChatResult`/`CallRecord` gain `attempted_fallbacks: int = 0` (header `x-litellm-attempted-fallbacks`) and `deployment_id: str | None` (`x-litellm-model-id`). Header names are confirmed by the lesson 8 pre-flight V1.
- **Disclosure.** Export appends `f"{variant_id}: {note}"` to `provenance.notes` for every variant with expectations, and E8 still protects provenance from `build_lesson`.
- `GatewayExpectations` is part of `RunConfig`.

**Tests.** `test_fallback_to_an_undeclared_model_fails_export_with_e11`; `test_fallback_without_attempted_fallbacks_header_fails_e11`; `test_cache_hit_without_the_lab_namespace_fails_e12`; `test_cache_hit_is_priced_at_zero`; `test_fallback_answer_is_priced_at_the_served_model`; `test_covered_call_to_a_non_demo_alias_is_a_config_error`; `test_uncovered_classifier_call_in_a_demo_variant_stays_strict`; `test_expectation_notes_are_appended_to_provenance`.

### EXT-4 Gateway errors as data (blocking: 8)

**Rationale.** In lesson 8 an outage is the measurement. Today a refused connection is retried up to `max_attempts=4` (`orchestration/retry.py`), the exhausted sample becomes `transport_error`, and E5 fails the run above 5%. A guardrail block (HTTP 400) raises `GatewayRequestError` and crashes the sample.

**API.**

```python
class GatewayError(Record):                     # lab/src/lab/domain/types.py
    kind: Literal["connection", "timeout", "rate_limit", "server", "guardrail", "client"]
    status: int | None
    message: str                                # truncated to 200 chars
    latency_ms: float

async def try_chat(self, role, messages, **kwargs) -> ChatResult | GatewayError  # RunContext
```

- `try_chat` makes **one attempt** with no lab retries. Allowed only in variants with `gateway.errors_as_data=True` and only with `expect=True` semantics (EXT-3 scope); otherwise `ConfigError`.
- The error is recorded as `CallRecord(kind="chat", error=GatewayError, usage=Usage(), cost 0)`. Its latency counts in `wall_ms`; nothing goes to `excluded_ms`.
- The sample status stays `ok`, so `transport_error_rate` and E5 do not count these calls. A **raised** error in the same variant still does.
- A 400 whose body is a LiteLLM guardrail error is `kind="guardrail"`. Other 4xx are `client`.
- `LiteLLMGateway` raises a typed `GatewayHttpError(status, body)` instead of the bare `GatewayRequestError` string, so classification is pure (`classify_gateway_error(status, body) -> kind`).

**Tests.** `test_refused_connection_is_one_attempt_and_an_ok_sample`; `test_guardrail_400_is_classified_as_guardrail`; `test_try_chat_outside_an_errors_as_data_variant_is_a_config_error`; `test_raised_transport_errors_still_count_toward_e5`.

### EXT-5 Composite datasets, per-variant strata, per-stratum sizes, polite HTTP fetch (blocking: 8, 9)

**Rationale.** Lesson 8 has two populations (a replayed benign stream and a labelled attack set) from two HF repos. Lesson 9 reads Qasper from HF and about 80 arXiv PDFs over HTTP. Today a lesson has one `DatasetSource` with one `DatasetInfo`, one sample size and every variant runs every selected sample. Running guard variants on traffic samples would cost money for meaningless records. It would also make `Measurement.sample_size` wrong, because E7 compares it with `VariantResult.sample_size`.

**API.**
- `DatasetSource.extra_infos: Sequence[tuple[DatasetInfo, DatasetSourceBackend]] = ()` (optional attribute, read with `getattr`). `lab datasets fetch|verify|lock` iterate `info` plus `extra_infos`. Each is admitted, locked and verified separately. `VerifiedFetcher.file(info, name)` accepts any of them.
- `Sample.dataset: str` (optional attribute; default = the primary `info.name`). `provenance.datasets` lists every info, with `sample_size` = the number of selected samples whose `dataset` is that info (0 for a source used only for corpus files, such as the arXiv PDFs).
- `FnVariant.strata: frozenset[str] | None = None` (None = every stratum). The runner plans only `(variant, sample)` pairs whose stratum is in the set. `VariantResult.sample_size` is then the variant's own count, and E7 keeps working unchanged.
- `LessonModule.default_sample: int | Mapping[str, int]`. With a mapping, selection is per stratum: a seeded prefix of each stratum, `--sample n` applies per stratum, and the prefix property holds per stratum. `stratify` is ignored when a mapping is given.
- `HttpFiles(..., min_interval_s: float = 0.0, user_agent: str | None = None)` (`adapters/hf_dataset.py`): downloads sequentially with at least `min_interval_s` between requests (arXiv asks for 3 s and a descriptive User-Agent).

**Tests.** `test_each_extra_dataset_is_admitted_and_locked_separately`; `test_variant_restricted_to_a_stratum_never_sees_other_samples`; `test_per_stratum_sample_sizes_keep_the_prefix_property`; `test_provenance_lists_every_dataset_with_its_own_sample_size`; `test_http_files_waits_between_requests` (fake clock).

### EXT-6 Derived slice results (blocking: 7)

**Rationale.** Lesson 7 shows the one-domain half of two runs as their own steps. E7 (`verify_measured_numbers`) requires `step.measurement.variant` to be a key of `results.variants`, and its metrics to equal that variant's. Re-running the variants on a stratum would double the cost of the two largest variants.

**API.**

```python
@dataclass(frozen=True)
class Slice:                                    # lab/src/lab/lesson_api.py
    id: str
    parent: str                                 # a variant id
    strata: frozenset[str]

LessonModule.slices: Sequence[Slice] = ()
```

- Export builds one `VariantResult` per slice from the parent's records filtered by stratum: metrics through the same `MetricSpec`s, diagnostics, intervals, `sample_size` = slice n, `manifest` = the parent's. It adds it to `LessonResults.variants` under the slice id. No LLM calls.
- Slice ids must not collide with variant ids, and a slice of a slice is not allowed (load-time `ConfigError`).
- E1–E5 and E11–E12 apply to the parent only; E7 verifies a slice like a variant.

**Tests.** `test_slice_metrics_equal_metrics_over_the_filtered_parent_records`; `test_step_measured_on_a_slice_passes_e7`; `test_slice_id_colliding_with_a_variant_is_rejected`; `test_slice_makes_no_gateway_calls`.

### EXT-7 Lesson lifespan (blocking: 6, 7)

**Rationale.** Lesson 6 needs one Postgres checkpointer pool for the whole run. Lesson 7 needs four persistent MCP stdio sessions. `prepare` returns `R` and the runner never closes it (`orchestration/runner.py:_prepare`). Opening per sample would add process start-up time to every MCP tool call, which is the anti-pattern lesson 7 warns about.

**API.**

```python
LessonModule.lifespan: Callable[[PrepareContext, R], AbstractAsyncContextManager[R]] | None = None
```

- The runner enters `lifespan(pctx, prepared)` after `prepare` and before the first sample. Variants receive the yielded value as `resources`. The runner exits it on completion, budget abort, crash or cancellation (`async with` around execution).
- Runs in every mode. In `--fake` and replay, `PrepareContext.postgres_url` is `None` (EXT-8), so lesson 6 falls back to `InMemorySaver`. MCP servers are local subprocesses and run anyway.
- Lifespan time is outside every sample's `wall_ms`.

**Tests.** `test_lifespan_is_closed_after_a_budget_abort`; `test_lifespan_is_closed_after_a_crash`; `test_variants_receive_the_yielded_resources`.

### EXT-8 `PrepareContext` additions (blocking: 1, 2, 3, 6, 9)

**Rationale.** Verified against `orchestration/context.py:535`: `PrepareContext` has `llm`, `embedder`, `vector_store`, `keyword_index`, `artifacts` and `roles`, but no clock, reranker, dataset access or database URL. Lesson 9 calibrates its gate on rerank scores of validation questions in `prepare`, and reads the validation split. Lesson 6 needs the lab Postgres URL. Lesson 3 times its own chunking. Lessons 1 and 2 build their tool pool and corpus from the full pinned files, not from the selected samples.

**API.** New fields: `clock: Clock`, `reranker: MeteredReranker | None` (role `reranker`, spend kind `prepare`), `files: DatasetFetcher` (verified, cached files of the lesson's locked datasets, including `extra_infos`), `postgres_url: str | None` (`PGVECTOR_URL` in live mode, `None` in fake and replay).

**Rule written into `lab/README.md`:** `prepare` receives only the selected samples, and `ArtifactCache` is keyed by lesson, `prepare_version` and dataset revision, **not by selection**. A prepared artifact (corpus, index, tool pool, calibration) must therefore not depend on which samples were selected. Lessons derive such sets from the full pinned files through `pctx.files`. Lessons 1, 2, 3 and 9 rely on this rule.

**Tests.** `test_prepare_can_read_a_locked_file_outside_the_selection`; `test_prepare_rerank_is_metered_as_prepare_spend`; `test_postgres_url_is_none_in_fake_mode`.

### EXT-9 Prepare spend in the pre-run estimate (non-blocking)

**Rationale.** `orchestration/estimate.py` estimates variants and warmup only. Prepare is metered live, so the caps still hold, but `lab estimate` understates lessons 2 (≈ US$ 0.027 of corpus embeddings) and 9 (≈ US$ 0.006).

**API.** `LessonModule.prepare_estimate: Callable[[], Sequence[CallEstimate]] | None = None`, added to the estimate as line `prepare` (with the safety factor). It takes no samples, by the EXT-8 rule.

**Tests.** `test_prepare_estimate_appears_as_its_own_line`.

### EXT-10 Cached-prompt tokens in estimates (blocking: 6)

**Rationale.** `CallEstimate` has prompt and completion tokens only (`lesson_api.py:108`), and `estimate_run` prices every prompt token at the full input price (`domain/budget.py`). Lesson 6's agent loops re-send a ~3k-token prefix: about US$ 0.15 measured with prefix caching, US$ 0.58 uncached. The uncached estimate × 1.5 = US$ 0.87, so the pre-run guard would refuse n = 12, although the live projection after 5 probe samples would show the real cost.

**API.** `CallEstimate.cached_prompt_tokens: int = 0` (must be ≤ `prompt_tokens`), priced at the cached-read price. `PlannedCalls` gains `cached_prompt_tokens_per_sample`. A lesson may claim caching only up to the `cached_prompt_share` that the probe run measured: `lab estimate` prints the assumed share next to the last measured `cached_prompt_share` diagnostic for that variant, and warns if the assumed share is higher.

**Tests.** `test_cached_prompt_tokens_are_priced_at_the_cached_rate`; `test_estimate_warns_when_assumed_cache_share_exceeds_the_measured_one`.

### EXT-11 Stage timings and span scoping (blocking: 2, 5, 7)

**Rationale.**
- Lesson 2's `retrieval_p50_ms`, lesson 7's `tool_ms_p50` and lesson 9's per-stage traces need stage durations in the record.
- Lesson 5 needs gateway generations nested under the app's spans. Today `traceparent` comes from `CALL_SCOPE`, which is the sample root span (`ports.CALL_SCOPE`, set by the runner), so every generation hangs off the root whatever `ctx.span` child is open.

**API.**

```python
def stage(self, name: str, metadata: Mapping[str, JSON] | None = None
          ) -> AbstractAsyncContextManager[SpanHandle]      # RunContext
SampleRecord.stages: dict[str, list[float]] = {}            # ms per occurrence, in order
```

- On enter, `stage` opens a child span of the current stage (or of the sample root) with the tracer, and sets `CALL_SCOPE.traceparent` to that child for calls made inside, restoring it on exit. It then appends the elapsed time to `stages[name]`. Rate-limit waits inside the stage are subtracted, matching `wall_ms`.
- `ToolMeteringCallback` (LangChain) and `ToolMeter.timed(name)` record each tool execution as a stage and count it, which replaces LCR-6. The stage name is the tool's `metadata["lab_stage"]`, default `tool`. Lesson 7 tags its handoff tools `lab_stage="handoff"`, so a handoff, which contains a whole worker run, never enters the domain-tool latency. Nested tool runs (a worker's tools inside a handoff) are recorded as their own occurrences.
- New aggregator in `domain/aggregate.py`: `stage_latency_p(stage, q, *, pooled=False)`. Per sample, the stage's durations are summed, then the percentile is taken over samples. With `pooled=True`, every occurrence is pooled (lesson 7's per-call tool p50). Returns `None` when no sample has the stage.
- With `NoopTracer` (fake, replay, tracing off), timings are still recorded from the injected clock.
- Lab-emitted generations (`[tracing] generations = "lab"`, `context.py:321`) attach to the current stage span, not to the sample root, so both generation modes produce the same tree.

**Tests.** `test_stage_records_elapsed_time_excluding_rate_limit_waits`; `test_gateway_calls_inside_a_stage_carry_the_stage_traceparent`; `test_traceparent_is_restored_after_the_stage`; `test_langchain_tool_runs_are_recorded_as_tool_stages`; `test_stage_latency_pooled_vs_per_sample`.

### EXT-12 Unmeasured blocks for judges (blocking: 2, 9)

**Rationale.** Lessons 2 and 9 grade answers with Ragas inside `run`, because `score` is pure. Judge calls then count in `wall_ms` (`excluded_ms` covers only rate-limit waits and transport retries), so latency chips would include evaluation time. A separate evaluation stage (CR-L3) would duplicate caching, cassettes and budget paths. An explicit excluded block does not.

**API.** `RunContext.unmeasured() -> AbstractAsyncContextManager[None]`: the elapsed time inside is added to `excluded_ms`. Only calls whose role is in `OVERHEAD_ROLES` (`judge`) are allowed inside. A generator, embedder or reranker call there raises `ConfigError`, so the block cannot hide pipeline time. Judge spend is metered and ledgered as today (`kind="judge"`, `judge_cost_usd` diagnostic), and `cost_per_1k` already excludes overhead roles. The block must be the last thing a variant does (enforced: a non-overhead call after the block raises).

**Tests.** `test_judge_time_inside_unmeasured_is_excluded_from_wall_ms`; `test_generator_call_inside_unmeasured_is_rejected`; `test_judge_spend_inside_unmeasured_is_still_ledgered`.

### EXT-13 Exact vector search (blocking: 2, 3, 9)

**Rationale.** `PgVectorStore` always creates an HNSW index (`adapters/pgvector_store.py:46`). With pgvector's default `hnsw.ef_search = 40`, `LIMIT 50` or `LIMIT 100` silently returns at most 40 rows, and a `WHERE` filter is applied after the approximate scan, so filtered searches can return fewer rows still. Recall@k and RRF over a "top-100" would be computed on truncated lists. `VectorStore.search(..., where=...)` already exists; only exactness is missing.

**API.** `vector_store(name, dim, *, exact: bool = False)` in `Deps` and `PrepareContext`. With `exact=True`, `PgVectorStore` creates no ANN index, so the planner runs an exact scan. `InMemoryVectorStore` is always exact. The flag is part of `RunConfig` through the lesson's prepare version (lessons bump `prepare_version` when they change it). `lab doctor` warns when a lesson declares `exact=False` and asks for `k > 40`.

**Tests.** `test_exact_store_returns_k_rows_beyond_ef_search` (`pg` marker); `test_filtered_exact_search_returns_only_matching_rows`; `test_memory_and_pg_exact_results_agree` (`pg` marker).

### EXT-14 Document conversion port, conversion cache and `lab convert` (blocking: 3, 9)

**Rationale.** Lessons 3 and 9 convert PDFs with Docling. Decisions: Docling runs under the opt-in compose profile `ocr` and only for one-off ingestion, and `make ocr-up` may stop Langfuse and TEI. Lesson 9's `prepare` also needs TEI (calibration), so `prepare` cannot run under `ocr-up`. Conversion must be a separate, cached, one-off step.

**API.**

```python
class ConvertOptions(Record):                   # lab/src/lab/ports.py
    ocr: Literal["off", "auto", "force"] = "off"
    table_mode: Literal["fast", "accurate"] = "fast"
    layout: bool = True
    page_range: tuple[int, int] | None = None   # 1-based, inclusive; lesson 3 OCRs single low-text pages

class Conversion(Record):
    document: JSON                              # DoclingDocument JSON
    text_by_page: list[str]
    pages: int
    elapsed_ms: float
    engine: str                                 # e.g. "docling-serve 1.40.0 / RapidOCR <ver>"

class DocumentConverter(Protocol):
    async def convert(self, data: bytes, *, filename: str, options: ConvertOptions) -> Conversion: ...

LessonModule.documents: Callable[[DatasetFetcher], Awaitable[Sequence[DocumentRef]]] | None = None
# DocumentRef(id, info: DatasetInfo, filename, options: tuple[ConvertOptions, ...])
PrepareContext.converter: CachedConverter | None
```

- Adapters: `DoclingServeConverter(url)` (`POST /v1/convert/file`, options mapped to docling-serve form fields, confirmed in the lesson 3 pre-flight); `PypdfTextExtractor` (in-process text layer, `engine="pypdf <ver>"`); `FakeConverter` (recorded fixtures).
- `CachedConverter` stores each conversion under `artifacts/conversions/<engine-id>/<sha256(data)>-<options-hash>.json`. On a miss, it calls the live converter. If `DOCLING_URL` is unset or unreachable, it raises `ConversionMissing("run make ocr-up && lab convert <lesson>")` instead of hanging.
- New CLI `lab convert <lesson>`: lists `documents(fetcher)` (selection-independent by the EXT-8 rule), converts every missing one sequentially, prints progress and total CPU time, and records no spend (Docling is local). `lab doctor` adds `docling.health`, which is `skipped` when `DOCLING_URL` is unset.
- Provenance: export adds one `ModelRef(role="converter", name=engine)` per distinct engine found in the conversions the variants used (variants return the engine ids they read). This replaces CR-L12 `static_models`. Contract CR-C1 is documentation only: `ModelRef.name` may name a non-gateway engine with its version.

**Tests.** `test_cached_conversion_is_reused_without_calling_the_converter`; `test_missing_conversion_without_docling_names_the_command_to_run`; `test_lab_convert_converts_only_missing_documents`; `test_docling_adapter_maps_options_to_form_fields` (recorded response); `test_converter_engines_appear_in_provenance`.

### EXT-15 Per-variant tracing policy (blocking: 5)

**Rationale.** Lesson 5 measures tracing itself: off, on, and sampled. Every variant is traced by the runner today (`Tracer.sample_span`), so "off" cannot be measured, and the SDK's `sample_rate` would be decided after the span exists.

**API.**

```python
@dataclass(frozen=True)
class TracingPolicy:                            # lab/src/lab/lesson_api.py
    mode: Literal["on", "off"] = "on"
    sample_rate: float = 1.0                    # 0 < rate <= 1

FnVariant.tracing: TracingPolicy = TracingPolicy()
```

- The trace id is deterministic (`trace_seed` exists). A sample is traced iff `mode == "on"` and `int(trace_id[16:], 16) < sample_rate * 2**64` (OTel's `TraceIdRatioBased` rule on the low 64 bits, which the Langfuse SDK v5 `sample_rate` also uses, so the lesson's snippet and the lab make the same decision). The decision is made **before** the span is created. An unsampled sample gets `NoopSpan`, and its `traceparent` carries flags `00`, so the gateway can honour the sampled bit. Lesson 5 reports whether it does.
- `SampleRecord.traced: bool` is added. For a sampled-out sample, `SampleRecord.trace_id` keeps the deterministic id that its `traceparent` carried, so lesson 5 can look up orphan gateway generations. It is `None` only when `mode == "off"`. Export picks trace links only from traced samples.
- Part of `RunConfig`. The CR-L7 "app" mode is not needed: lesson 5's app spans are `ctx.stage` spans (EXT-11), which use the SDK v5 `start_as_current_observation` that the prose shows.

**Tests.** `test_tracing_off_creates_no_span_and_no_traceparent`; `test_sampling_decision_is_deterministic_and_made_before_the_span`; `test_unsampled_traceparent_has_flags_00`; `test_sampled_share_is_close_to_the_rate_over_10k_ids`.

### EXT-16 Post-run enrichment hook and `TraceReader` port (blocking: 5)

**Rationale.** Lesson 5's numbers must come from what Langfuse stored. That only exists after ingestion, outside the pure `score`, and must not make `lab export` call the network.

**API.**

```python
class TraceReader(Protocol):                    # lab/src/lab/ports.py
    async def observations(self, trace_id: str) -> list[JSON]: ...

@dataclass(frozen=True)
class Enrichment:                               # lab/src/lab/lesson_api.py
    version: str
    variants: frozenset[str]
    run: Callable[[TraceReader, Sequence[SampleRecord]], Awaitable[Mapping[str, Scores]]]
    timeout_s: float = 120.0

LessonModule.enrichment: Enrichment | None = None
```

- `LangfuseTraceReader` reads `GET /api/public/v2/observations?traceId=<id>` (Langfuse v4 runs events-only, so `GET /api/public/traces/{id}` is disabled; see `infra/README.md`). It polls until the observation count stops changing or `timeout_s` passes. The fake reads JSON fixtures.
- `lab run` calls `enrichment.run` after a listed variant finishes and the tracer flushes. Results go to `enrichment.jsonl` next to `samples.jsonl`, keyed by `enrichment.version` (part of `RunConfig`). Aggregation sees the scores merged over `SampleRecord.scores`; enrichment keys must not collide with `score` keys.
- New export issue `E13 enrichment_missing` (blocking) when a listed variant has no enrichment for the cached records. `lab export` never calls the reader.
- `lab enrich <lesson> [--variant v]` re-runs only the enrichment (ingestion can lag).

**Tests.** `test_enrichment_scores_are_merged_into_aggregation`; `test_missing_enrichment_fails_export_with_e13`; `test_enrichment_version_changes_the_config_hash`; `test_trace_reader_polls_until_observations_settle` (fake clock); `test_enrichment_key_colliding_with_a_score_is_rejected`.

### EXT-17 `PromptRegistry` port (blocking: 5)

**Rationale.** Lesson 5 registers two prompt versions in Langfuse and links generations to them. A lesson-local wrapper would have to build its own Langfuse client from credentials, which breaks the rule that adapters are wired in `wiring.py`.

**API.**

```python
class PromptRef(Record):
    name: str
    version: int
    label: str | None

class PromptRegistry(Protocol):                 # lab/src/lab/ports.py
    async def ensure(self, name: str, text: str, *, labels: Sequence[str] = ()) -> PromptRef: ...
    async def get(self, name: str, *, label: str) -> PromptRef: ...
```

`ensure` is idempotent: it creates a version only if the latest version's text differs.

Linking a call to a prompt version: `RunContext.chat(..., prompt: PromptRef | None = None)` carries the reference.
- **Gateway generations** (`generations = "gateway"`, today's default): the reference is sent as `proxy={"metadata": {...}}` (EXT-2). The keys are the ones lesson 5's spike shows the `langfuse_otel` callback maps to the observation's prompt name and version.
- **Lab generations** (the spike's fallback): `SpanHandle.generation(..., prompt=PromptRef)` passes the SDK prompt client to `start_observation(prompt=...)`. The client comes from a cached `get_prompt(name, version=)`. A new env override `LAB_TRACING_GENERATIONS` (same pattern as `LAB_MAX_TOKENS` in `adapters/settings.py`) switches the mode for one run, together with infra INF-7, which turns the gateway callback off. Adapters: `LangfusePromptRegistry` (SDK v5 `create_prompt`/`get_prompt`/`update_prompt`) and `InMemoryPromptRegistry` (fake and replay). Exposed as `PrepareContext.prompts` and `RunContext.prompts`. Prompt text hashes are part of the variant config through `params`.

**Tests.** `test_ensure_creates_no_version_when_text_is_unchanged`; `test_in_memory_registry_matches_the_port_contract` (shared contract test run against both adapters, the Langfuse one under the `live` marker).

### EXT-18 Shared retrieval derivers (non-blocking)

**Rationale.** Lessons 2, 3 and 9 need the same pure pieces: tokenization, RRF fusion and chunkers. Lessons must not import each other.

**API.** `lab/src/lab/retrieval/`:
- `tokenize.py`: `bm25_tokens(text, stopwords=ENGLISH) -> list[str]`, with lowercase tokens `[a-z0-9]+(?:-[a-z0-9]+)*`, so `IL-6`, `IL-2` and `H3K27` stay whole and distinct. `Bm25Index` keeps its current `[a-z0-9]+` tokenizer by default (which splits `IL-6` into `il`, `6`) and gains `tokenizer: Callable[[str], list[str]] | None = None`. The factory `PrepareContext.keyword_index()` (today without arguments, `orchestration/context.py:542`) becomes `keyword_index(*, k1=1.5, b=0.75, tokenizer=None)`, so lesson 2's `k1=1.2` and tokenizer reach the index.
- `fusion.py`: `rrf(rankings: Sequence[Sequence[str]], k: int = 60, top: int | None = None) -> list[tuple[str, float]]`, with ties broken by first appearance.
- `chunking.py`: `fixed_windows(text, tokens, overlap)`, `recursive_split(text, max_tokens, separators)`, `section_chunks(items, max_tokens)` (heading path kept, tables whole up to the cap, then split by rows).

All pure, with token counts from `adapters/tokens.py`'s counter passed in.

**Tests.** Property tests: RRF is order-invariant for identical rankings, and chunkers never exceed `max_tokens`. Unit tests on real BioASQ, ViDoRe and Qasper snippets.

### EXT-19 Prose helpers (non-blocking)

**Rationale.** Lessons quote diagnostics, configuration constants and noisy comparisons in prose. Typed literals go stale, and E7 only checks step metrics.

**API** (`lab/src/lab/authoring.py`, next to `fmt_metric`):
- `fmt_diag(results, variant, key, *, format, precision=0, unit=None) -> str`: formats a diagnostic or a mean score with `format_value` and an ad-hoc `MetricDef`.
- `fmt_param(results, variant, key, *, unit=None) -> str`: formats a value from `RunConfig.variant_params`, for example a 2 s timeout.
- `interval(results, variant, metric) -> tuple[float, float] | None`, read from `diagnostics.intervals`.
- `differs(results, metric, a, b) -> str`: "rises from X to Y" or "falls from X to Y" when the intervals do not overlap, else "X versus Y, inside the noise at n = …".
- `wilson_halfwidth(results, variant, metric) -> str`: "±N points".

**Tests.** `test_differs_says_inside_the_noise_when_intervals_overlap`; `test_fmt_param_reads_the_recorded_config`; `test_fmt_diag_uses_contract_formatting`.

### EXT-20 Extra source digests (non-blocking)

**Rationale.** `source_digest` hashes only the variant function (`lesson_api.py:160`). Editing a scorer helper, an MCP server or a guardrail module without a `version` bump leaves cached records looking fresh (E2 is silent).

**API.** `LessonModule.source_paths: Sequence[str] = ()` (repo-relative files or directories), whose content hash is folded into every variant's digest. By default, the lesson package directory is always included, so lessons only list files outside it (for lesson 8: `infra/litellm/config.yaml`, `infra/litellm/guardrails/lesson8_guards.py`).

**Tests.** `test_editing_a_listed_source_file_marks_runs_stale`; `test_lesson_package_files_are_included_by_default`.

### EXT-21 Optional dependency extras (blocking: 2–9)

Verified against `lab/pyproject.toml`: extras `retrieval` (psycopg, pgvector, rank-bm25) and `eval` (ragas>=0.2) exist. Nothing else that the lessons need is present.

| Extra | Adds | Lessons |
|---|---|---|
| core | `pyarrow` (parquet for HF datasets) | 2, 3, 4, 5, 8, 9 |
| `eval` | `deepeval==4.3.6`; Ragas pinned to the current release in `uv.lock` (decisions) | 2, 4, 9 |
| `agents` | `langchain>=1.0,<2`, `langgraph>=1.2,<1.3`, `langgraph-checkpoint-postgres`, `langgraph-checkpoint-sqlite`, `psycopg[binary,pool]`, `mcp>=2.3,<2.4`, `langchain-mcp-adapters>=0.3,<0.4` | 6, 7 |
| `docs` | `pypdf`, `rapidfuzz` (CER and fuzzy matching) | 3, 9 |

`make lab-check` installs all extras. Versions are pinned in `uv.lock`.

### EXT-22 `GatewayEmbeddings` for Ragas (conditional)

Needed only if the pinned Ragas answer metric needs embeddings. `AnswerCorrectness` does (semantic similarity); `FactualCorrectness` does not. Decisions: use `FactualCorrectness` if `AnswerCorrectness` is legacy in the pinned release. If needed: `lab.adapters.langchain_model.GatewayEmbeddings(embedder: MeteredEmbedder, role="judge")`, a LangChain `Embeddings` over the metered embedder, metered as overhead role `judge`. Test: `test_ragas_embeddings_are_metered_as_judge_spend`.

### EXT-23 Non-streaming requests (contingency)

Only if lesson 8 pre-flight V4 shows that LiteLLM's streaming iterator hook cannot replace content. `ChatRequest.stream: bool = True`. With `False`, `ttft_ms` is `None`, latency is the full response time, and usage comes from the response body. Allowed only for covered calls in variants with gateway expectations (EXT-3), and part of `RunConfig`. Test: `test_non_streaming_request_has_no_ttft_and_exact_usage`.

### EXT-24 OpenCode Go request requirements (blocking: all live lessons)

**Rationale.** Decisions (2026-11-30) move every chat and embedding alias to OpenCode Go. The infra README records what Go enforces, verified live: a request without `x-opencode-session` gets HTTP 400 `MissingSessionID`. Usage is capped per 5-hour window (20% of the monthly allowance) and per week (50%). Weekdays 01–04 and 06–10 UTC bill at 2× list, which would double `list_cost` and make cost chips depend on the hour of the run. The lab sends no such header today (`adapters/litellm_gateway.py`), so every live call would fail.

**API.**
- `ChatRequest.session: str | None = None` and the same field on embedding requests. `RunContext` sets it to `f"lab-{lesson}-{config_hash[:12]}-{sample_id}"`, so every call of one sample is one Go session: agent loops, retries and the judge included. Prepare uses `f"lab-{lesson}-prepare-{prepare_version}"`, and `lab doctor` uses `lab-doctor-<random>`. `LiteLLMGateway` sends it as `x-opencode-session` on every chat and embedding request. The session id is **not** part of the call cache key or the cassette match key, so replay is unaffected.
- Quota stop: an HTTP 429 whose body names Go's usage limit (exact text pinned in the pre-flight and stored as a recorded fixture) raises `ProviderQuotaExhausted`. It is not retried. The runner stops scheduling, keeps every completed record in the cache, and prints the window reset time from the error if present. A rerun resumes from the cache. Ordinary 429s keep today's retry path.
- Surcharge windows: `lab/config/pricing.toml` gains `[[surcharge_windows]]` (`days = "mon-fri"`, `utc = "01:00-04:00"` and `"06:00-10:00"`, `factor = 2.0`). A live `lab run` refuses to start inside a window unless `--force` is given. `lab estimate` warns when the projected duration crosses one. A record whose `gateway_cost_usd` is about 2× the lab's price (the existing deviation diagnostic) makes `lab report` warn about a surcharge.
- `lab doctor` adds `opencode.usage`: `GET https://opencode.ai/inference/go/v1/usage` with the lab's `OPENCODE_API_KEY` and `User-Agent: applied-ai-lab/<version>`. It reports the remaining share of the 5-hour and weekly windows, and it is `skipped` without a key.
- Already satisfied: the cost cross-check. `x-litellm-response-cost` equals Go's `usage.opencode.list_cost` (infra README), and the lab already compares `gateway_cost_usd` with its own price per call (`domain/diagnostics.py`).

**Tests.** `test_every_gateway_call_carries_the_sample_session_header`; `test_session_header_is_not_part_of_the_cache_key`; `test_quota_exhaustion_stops_the_run_without_retrying_and_keeps_records`; `test_run_refuses_to_start_inside_a_surcharge_window_without_force` (fake clock); `test_doctor_usage_check_is_skipped_without_a_key`.

## 4. Layered Architecture Plan (Inside-Out)

- **Layer 1: Derivers (pure).**
  - `domain/budget.py`: cached tokens (EXT-10).
  - `domain/aggregate.py`: `stage_latency_p` (EXT-11).
  - `domain/verification.py`: E11/E12 rules (EXT-3), E13 (EXT-16).
  - `domain/sampling.py`: per-stratum sizes (EXT-5).
  - `domain/slices.py`: slice results (EXT-6).
  - `domain/gateway_errors.py`: `classify_gateway_error` (EXT-4).
  - `domain/tracing.py`: `is_sampled` (EXT-15).
  - `retrieval/*` (EXT-18) and authoring helpers (EXT-19).
- **Layer 2: Orchestration.**
  - `orchestration/context.py`:
    - `RunContext`: `try_chat`, `stage`, `unmeasured`, `prompts`, and the `proxy`/`expect` arguments.
    - `PrepareContext`: new fields.
    - `CachedConverter`.
  - `orchestration/runner.py`: lifespan, strata planning, tracing policy, enrichment.
  - `orchestration/export.py`: slices, expectation notes, converter provenance.
  - `orchestration/estimate.py`: prepare line, cached tokens.
  - `orchestration/datasets.py`: extra infos.
- **Layer 3: Adapters.**
  - `litellm_gateway.py`: `x-opencode-session` (EXT-24), quota errors, proxy keys, typed HTTP errors, fallback headers, non-streaming.
  - `pgvector_store.py`: exact search.
  - `hf_dataset.py`: `HttpFiles` interval and User-Agent.
  - New adapters: `docling_converter.py`, `pdf_text.py`, `fake_converter.py`, `langfuse_reader.py`, `prompt_registry.py`.
  - `langchain_model.py`: tool stages, optional `GatewayEmbeddings`.
  - `fake_gateway.py`: cache, guardrail and error scripting.
  - `wiring.py`.
- **Layer 4: Entrypoints.**
  - `cli.py`: `lab convert`, `lab enrich`.
  - `doctor.py`: reasoning probe, `docling.health`, exact-search warning, `opencode.usage` (EXT-24).
  - `lab/config/models.toml`: `reasoning`, `[gateway_demo]`, lesson 8 roles.
  - `lab/config/pricing.toml`: `[[surcharge_windows]]` (EXT-24) and the OpenRouter Gemini entry (with INF-10).

## 5. Files Impacted

- **Modify:**
  - `lab/src/lab/lesson_api.py`
  - `lab/src/lab/ports.py`
  - `lab/src/lab/domain/{types,config,budget,aggregate,verification,sampling,provenance,diagnostics,issues}.py`
  - `lab/src/lab/orchestration/{context,runner,export,estimate,datasets,report}.py`
  - `lab/src/lab/adapters/{litellm_gateway,pgvector_store,hf_dataset,langchain_model,fake_gateway,replay_gateway}.py`
  - `lab/src/lab/{authoring,cli,doctor,wiring}.py`
  - `lab/config/models.toml`
  - `lab/pyproject.toml`
  - `lab/README.md` (prepare rule, `lab convert`, `lab enrich`, ocr workflow)
- **Create:**
  - `lab/src/lab/domain/{slices,gateway_errors,tracing}.py`
  - `lab/src/lab/retrieval/{__init__,tokenize,fusion,chunking}.py`
  - `lab/src/lab/adapters/{docling_converter,pdf_text,fake_converter,langfuse_reader,prompt_registry}.py`
  - Tests under `lab/tests/` mirroring each module.

## 6. Testing & Verification Strategy

- **Unit:** every test named in §3. Layer 1 tests use no I/O, and clocks are injected.
- **Integration:**
  - respx-mocked gateway for EXT-2, EXT-3, EXT-4, EXT-23 and EXT-24 (session header, quota body).
  - `pg` marker for EXT-13.
  - Recorded docling-serve responses for EXT-14.
  - Recorded Langfuse v2 observation responses for EXT-16.
  - A `live` marker for the Langfuse prompt registry.
- **Regression:** the `demo` lesson's fake run, replay and export stay byte-identical. Existing config hashes change only where a new `RunConfig` field is non-default.
- **Seed data:** the lesson fixtures named in each lesson plan. Each lesson's first fake-mode run exercises its blocking extensions end to end.
