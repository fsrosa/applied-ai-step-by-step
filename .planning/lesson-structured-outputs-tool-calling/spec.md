---
state: confirmed
complexity: medium
ticket: N/A
branch: main
---

# Specification: Lesson `structured-outputs-tool-calling`

Title (catalog): **Structured outputs & tool calling**. Track: Foundations. Level: intermediate. Reading time: 12 min.

Binding inputs: `AGENTS.md`, `.planning/decisions.md` (wins on conflict), `.planning/lesson-contract/spec.md`, `contract/src/lesson_contract/{models,authoring}.py`, `.planning/lab/spec.md` §4 and §9 (this plan builds on the worked example), `.planning/infra/spec.md`. Storyboard and prose: `narrative.md`.

## 1. Summary & Goals

The lesson shows how to get a call an application can execute out of a model, measured step by step on real function-calling questions. It starts with "reply only with JSON" and `json.loads`. Then it adds JSON mode, a validator that turns the function's own spec into rules plus one retry, and provider-enforced strict schemas. Finally it switches to native tool calling and shows what happens when the toolset grows from 5 to 48 functions, and how an embedding shortlist brings cost back down.

The problem it tells: **a model that is right most of the time still produces calls an application cannot run**. Prose output breaks the parser, JSON mode produces the wrong keys or out-of-enum values, and large toolsets inflate every request. Each layer removes one class of failure, and each one has a cost that the lesson measures.

Goals:
- Every number shown is produced by `lab run` on BFCL v3 through the LiteLLM gateway (`chat-small` → `deepseek-v4.1-flash`, `embed` → `qwen3-embedding-8b`, 1024 dims; provider OpenCode Go per decisions).
- Scenes use **real BFCL questions and functions** (no flight analogy, per decisions.md). Payload previews come from recorded outputs, never typed by hand.
- The whole lesson run fits **US$ 0.50** with the lab's 1.5× safety factor applied to the pre-run estimate (§6).

Non-goals: parallel calls, multi-turn BFCL categories, executable BFCL categories, BAML (charter allows it as a comparison inside one lesson, but this lesson keeps it to the "In production" text).

## 2. Dataset

| Field | Value |
|---|---|
| Name | Berkeley Function Calling Leaderboard (BFCL) v3 |
| URL | https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard |
| License | **Apache-2.0** (HF card metadata `license: apache-2.0`, verified 2026-11-30 via `GET /api/datasets/...`; `gated: false`, `private: false`) |
| Revision pin | `61fc0608cfd831fcfbbaa676ebdfef0ed963eeda` (current `sha`, verified 2026-11-30) |
| Files | `BFCL_v3_simple.json` (400 rows), `BFCL_v3_multiple.json` (200 rows), ground truth in `possible_answer/<same name>` |
| Subset string | `"simple + multiple (stratified sample)"` |
| Sample size | **n = 100**: 50 `simple` + 50 `multiple` (`stratify=True`, seeded prefix, see §6 for why not 200) |
| Redistributable | `True` (Apache-2.0 with attribution). Test fixtures: ≤ 5 rows per stratum under `lab/tests/fixtures/datasets/structured-outputs-tool-calling/` + `ATTRIBUTION.md`. |

Shape (verified on the pinned files): JSON Lines despite the `.json` extension. Question: `{"id", "question": [[{"role": "user", "content": ...}]], "function": [{"name", "description", "parameters": {"type": "dict", "properties", "required"}}]}`. Answer: `{"id", "ground_truth": [{"<fn name>": {"<param>": [acceptable values...]}}]}`, where `""` inside the list means "may be omitted".

Measured facts used for planning (pinned revision, simple + multiple): 957 function definitions; mean ~129 tokens per function JSON (chars/4), p90 ~168; mean question ~21 tokens; mean own-function payload per sample ~206 tokens (simple ~130, multiple ~360). Parameter types: `string` 1,379, `integer` 756, `float` 242, `array` 194, `boolean` 103, `dict` 13, `tuple` 4, `any` 2. Params with `enum`: 88. Params with `minimum`/`maximum`: 1. Dotted function names: 479 of 957.

### 2.1 Quirks the loader normalises (pure functions in `dataset.py`)

1. **JSON Lines** with `.json` extension: parse line by line.
2. **BFCL type names → JSON Schema**: `dict` → `object`, `float` → `number`, `tuple` → `array`, `integer`/`string`/`boolean`/`array` unchanged, `any` → no type constraint. Nested `items`/`properties` are converted recursively.
3. **Dotted names** (`math.factorial`) are invalid OpenAI tool names (`^[a-zA-Z0-9_-]{1,64}$`). Reversible mangling for `tools=` only: `.` → `__dot__`, collision-checked across the 48-tool set; text and schema prompts keep the original name.
4. **Strict-schema exclusions**: a sample is dropped from the pool (for **all** variants, so every step sees the same questions) if any of its own functions has a parameter that strict mode cannot express: `any`, or `dict` without `properties`. The count dropped is reported in `provenance.notes` and in the methodology line of step 1.
5. **Optional params in strict mode**: strict requires every property in `required` and `additionalProperties: false`. Optional BFCL params become `[T, "null"]`; `null` is treated as "omitted" by the scorer.
6. **Ground-truth comparison** follows a documented subset of the BFCL AST checker. Function name must match after un-mangling. Every required param must be present. Each value must be in the acceptable list, with BFCL coercions: an int is accepted for `float`, and strings are compared case-insensitively after stripping spaces and the characters `,./-_*^`. Lists are compared element-wise. An optional param is either absent/null or acceptable.

### 2.2 Scene anchors (real rows)

- `simple_61`: *"Predict whether a person with weight 150lbs and height 5ft 10in who is lightly active will get type 2 diabetes."* Function `diabetes_prediction(weight: integer, height: integer [inches], activity_level: enum[sedentary, lightly active, moderately active, very active, extra active])`. Ground truth `weight=150, height=70, activity_level="lightly active"`. Used for steps 1–4 because it has an enum, an integer and a unit conversion.
- `multiple_2`: *"What is the capital of Brazil?"* Candidates `country_info.largest_city`, `country_info.capital`, `country_info.population`. Ground truth `country_info.capital(country="Brazil")`. Used for steps 5–8 because the candidates are near-duplicates.

If the anchors are not in the sampled prefix, `build_lesson` uses the first sampled record of the same stratum that matches the step's selector. Sample pinning was rejected (`.planning/lab-extensions/spec.md` §2.1): it would break the prefix property of `--sample`.

## 3. Variants (one per measured step)

All variants use role `generator` → alias `chat-small` (`deepseek-v4.1-flash`), `temperature=0`, and `max_tokens=512`. Reasoning is off in the gateway deployment (infra INF-1) and checked by `lab doctor` (EXT-1). The output model `CallOutput` records `raw_text`, `raw_tool_calls`, `parsed` (`{name, arguments}` or `null`), `parse_error`, `violations` (list of validator messages on the final attempt), `attempts`, and `shortlist` (names, or `null`). Semantic failures are returned, never raised (lab §4.1).

| # | Variant id | Version | What it does | Calls per sample |
|---|---|---|---|---|
| 1 | `prompt_only` | 1 | System prompt lists the sample's function specs as JSON and says *"Reply only with a JSON object {\"name\": ..., \"arguments\": {...}}"*. The code calls `json.loads(content)` as is: no fence stripping, no cleanup. | 1 |
| 2 | `json_mode` | 1 | Same prompt + `response_format={"type": "json_object"}`. | 1 |
| 3 | `validate_retry` | 1 | `json_mode` + a validator generated from the function spec: a Pydantic model per function covering required params, BFCL types (no numeric strings, ints for `integer`), enum membership, unknown keys forbidden, and the function name among the candidates. On failure: **one** retry that appends the assistant's output and a user message with the validator errors verbatim. | 1–2 |
| 4 | `strict_validated` | 1 | `response_format={"type": "json_schema", "json_schema": {"strict": true, ...}}`. For `simple` the schema is `{name: const, arguments: <params>}`; for `multiple` it is `anyOf` over candidates. The same validator and single retry as #3 stay on (defence in depth). The variant also records whether the provider accepted `json_schema`. | 1–2 |
| 5 | `native_tools_5` | 1 | `tools=` own functions padded to **5** with distractors (seeded per sample id, from the **full pinned pool of 957 functions** in both files minus the sample's own names, deduplicated by name, order shuffled). The pool is built by the loader from the whole pinned files, never from the selection, so a sample's tool set does not depend on `--sample`. `tool_choice="auto"`, and `extra={"parallel_tool_calls": False}` (a provider parameter, sent in `extra_body`). The first tool call is validated (same validator, one retry). A **stub executor** returns `{"status": "stub", "note": "BFCL simple/multiple functions are not executable"}`. A second call produces the final text answer. | 2–3 |
| 6 | `native_tools_48` | 1 | Same as #5, padded to **48**. The 48-tool set is a superset of the 5-tool set for the same sample. | 2–3 |
| 7 | `tool_shortlist_6` | 1 | Embeds the question (`ctx.embedder`, role `embedder` → `embed` → `qwen3-embedding-8b`). Picks the top 6 by cosine from the **sample's 48-tool set**, using description embeddings precomputed in `prepare`. Binds only those, then runs the #5 loop. Diagnostic score `shortlist_hit` = expected function in the top 6. | 1 embed + 2–3 |
| 8 | (recap) reuses `tool_shortlist_6` | | | |

Correctness for tool variants is judged on the **first validated tool call**; the second call measures the loop's cost and latency honestly (prose says the tool results are stubs).

`prepare` (version `1`): embeds the `name + description` of all 957 pool functions once (`InMemoryVectorStore`). Embeddings are cached in the artifact directory keyed by the sha256 of each text. The full pool is read through `pctx.files` (EXT-8), so the cached artifact is the same whatever `--sample` selected. Spend kind `prepare`: counted in the budget, not in step metrics. `prepare_estimate` (EXT-9) declares the ≈ 123 k embedding tokens.

## 4. Metrics (`MetricDef`s, chip order)

Denominator is always `ok` samples (`n` = `Measurement.sample_size`). Per-sample scores come from `scoring.score(sample, output)` (pure): `{"parsed": bool, "valid": bool | None, "off_spec": bool, "correct": bool, "shortlist_hit": bool | None, "retried": bool}`. `off_spec = parsed and not valid`. It is `False` (not `None`) for unparsed samples, so `rate("off_spec", True)` has every `ok` sample as its denominator. `rate("valid", False)` would divide by parsed samples only. `valid` is computed by the same pure validator for **every** variant, including `prompt_only` and `json_mode`, which do not validate at run time.

| id | label | format | precision | unit | better | Computation |
|---|---|---|---|---|---|---|
| `parse_failure_rate` | Parse failures | percent | 1 | null | down | `rate(parsed == False)`. Parse fails when the final attempt has no JSON object with `name` + `arguments` (text variants), or no tool call (tool variants). |
| `schema_violation_rate` | Schema violations | percent | 1 | null | down | `rate("off_spec", True)`: share of **all** samples whose final call parsed but failed the validator. Samples that did not parse are not violations: they already count as parse failures. |
| `success_rate` | Correct calls | percent | 0 | null | up | `rate("correct")`, BFCL AST subset (§2.1 item 6). |
| `latency_p50_ms` | Latency p50 | duration_ms | 0 | null | down | `latency_p(50)` of `wall_ms` (retries, stub execution and the second tool-loop call included; transport retries excluded, lab §5.1). |
| `tokens_per_request` | Tokens / request | integer | 0 | tokens | down | `tokens_per_request(roles=("generator",))`: prompt + completion across all generator calls. |
| `cost_per_1k_usd` | Cost / 1k requests | usd | 2 | null | down | `cost_per_1k(roles=("generator", "embedder"))` at `pricing.toml` prices (cached input priced at the cache-read rate). |
| `llm_calls_per_request` | LLM calls / request | decimal | 2 | calls | down | `llm_calls_per_request(roles=("generator",))`. |

Seven metrics (limit is 8). `cached_prompt_share` is a framework diagnostic. Shortlist hit rate (mean of `shortlist_hit`), retry rate (mean of `retried`) and `json_schema` acceptance (from `output.json_schema_accepted`) are computed by `build_lesson` from `VariantResult.records` (pure) and formatted with `fmt_diag` (EXT-19). They are quoted in prose, not chips.

## 5. Claims (`narrative.CLAIMS`; export fails with E6 if any does not hold)

| id | Statement in prose | `holds(results)` |
|---|---|---|
| C1 | JSON mode lowers parse failures vs prompt-only | `json_mode.parse_failure_rate < prompt_only.parse_failure_rate` |
| C2 | JSON mode still produces calls that break the spec | `json_mode.schema_violation_rate > 0` |
| C3 | Validation + one retry reduces violations | `validate_retry.schema_violation_rate < json_mode.schema_violation_rate` |
| C4 | The retry costs extra calls | `validate_retry.llm_calls_per_request > json_mode.llm_calls_per_request` |
| C5 | Strict schema needs no more retries than validation alone | `strict_validated.llm_calls_per_request <= validate_retry.llm_calls_per_request` |
| C6 | 48 tools multiply tokens per request | `native_tools_48.tokens_per_request >= 4 * native_tools_5.tokens_per_request` |
| C7 | 48 tools cost more per 1k | `native_tools_48.cost_per_1k_usd > native_tools_5.cost_per_1k_usd` |
| C8 | The shortlist brings tokens back near the 5-tool level | `tool_shortlist_6.tokens_per_request < 0.5 * native_tools_48.tokens_per_request` |

Accuracy differences between 5, 48 and 6 tools are **not** claimed. Prose quotes them neutrally ("moves from X to Y") with the Wilson interval from diagnostics, because BFCL-level accuracy changes at n = 100 may be within noise (lab §5.7). If `lab report` shows a non-overlapping drop, a claim and stronger wording may be added in a later revision.

## 6. Cost estimate

Prices are the OpenCode Go **list** prices (decisions: "Cost metric"), read from `GET https://opencode.ai/inference/go/v1/models` on 2026-11-30 and mirrored in `lab/config/pricing.toml` version `2026-11-30-go`, in USD per 1M tokens:

| Upstream id | Alias | Input | Cached read | Output | Note |
|---|---|---|---|---|---|
| `deepseek-v4.1-flash` | `chat-small` | 0.15 | 0.003 | 0.60 | Go bills 2× on weekdays 01–04 and 06–10 UTC; runs are scheduled outside those windows |
| `qwen3-embedding-8b` | `embed` | 0.01 | n/a | n/a | `dimensions: 1024` |

Per-sample token estimate (chars/4 on the pinned data; 50/50 strata; system prompt ~120 tokens; no reasoning tokens; no cache discount assumed):

| Variant | Input tok | Output tok | Notes |
|---|---|---|---|
| `prompt_only` | 390 | 60 | |
| `json_mode` | 390 | 60 | |
| `validate_retry` | 560 | 80 | assumes a 30% retry rate (worst case) |
| `strict_validated` | 640 | 60 | schema tokens counted as input |
| `native_tools_5` | 1,550 | 100 | 2 calls, 5 × 129-token tools |
| `native_tools_48` | 12,650 | 100 | 2 calls, 48 × 129-token tools |
| `tool_shortlist_6` | 1,810 | 100 | + 21 embedding tokens |
| **Total / sample** | **17,990** | **560** | |

Run total at n = 100: input 1.80 M × $0.15 = **$0.270**, output 56 k × $0.60 = **$0.034**. `prepare` embeddings (957 × 129 ≈ 123 k tokens) cost **$0.001**, and warmup is negligible. **Estimate ≈ $0.30; with the 1.5× safety factor, $0.46 < $0.50.** At n = 120 the same estimate is $0.37 (× 1.5 = $0.55), over the cap. In practice it should be lower: the second tool-loop call and the shared distractor prefix hit DeepSeek's implicit cache at $0.003/M.

Sensitivity:
- Prices are Go list prices, with no promotion to lose. If Go raises them or a run lands in a 2× window, `lab estimate` shrinks n (n = 80 ≈ $0.24, × 1.5 = $0.37) instead of switching models. The spec's n is a default.
- Reasoning tokens: the EXT-1 doctor probe must show 0 before any live run. If the provider cannot turn reasoning off, output could grow 5–20×, and the run waits (decisions: reasoning off for every measured call).
- Why not n = 200 (the worked example's number): at 200, the estimate × 1.5 is ≈ $0.91.

Development smoke runs (`--sample 10`, all variants) cost ≈ $0.03 each; they come out of the $5 total, not this lesson's cap.

## 7. Lesson-specific resources

- **Validator factory** (`validation.py`, pure): `build_validator(function_spec) -> type[BaseModel]` plus `validate(call, candidates) -> list[str]` (human-readable messages used verbatim in the retry prompt).
- **Strict schema builder** (`schemas.py`, pure): `strict_schema(functions) -> dict`, `tool_specs(functions, mangle) -> list[ToolSpec]`.
- **Distractor pool** (`tools.py`, pure, seeded): `distractors(sample, pool, k, seed) -> list[Function]`; nested property (k=5 ⊂ k=48).
- **Stub executor** (`tools.py`, pure): fixed JSON result, says it is a stub.
- **Shortlist index**: `InMemoryVectorStore` from `prepare` (no pgvector needed; 957 vectors × 1024 dims).
- No FastAPI, no database.

## 8. Layered Architecture Plan (Inside-Out)

Package: `lab/src/lab/lessons/structured_outputs_tool_calling/`.

- **Layer 1: Derivers (pure)**
  - `dataset.py`: `parse_rows(jsonl_text, answers_text) -> list[BfclSample]`, `to_json_schema(bfcl_params)`, `mangle(name)`/`unmangle(name)`, `strict_expressible(functions) -> bool`. `BfclSample(id, stratum: "simple" | "multiple", question: str, functions: tuple[Function, ...], ground_truth: GroundTruth)`.
  - `schemas.py`, `validation.py`, `tools.py` (§7).
  - `parsing.py`: `parse_text_call(raw) -> (call | None, error | None)`, `parse_tool_call(tool_calls, unmangle) -> ...`.
  - `scoring.py`: `score(sample, output) -> Scores`, `bfcl_match(call, ground_truth) -> bool`.
  - `metrics.py`: `METRICS: list[MetricSpec]` (§4) using `lab.domain.metric_defs` factories with this lesson's labels and descriptions.
  - `narrative.py`: `build_lesson(results) -> Lesson`, `CLAIMS`, scene builders per step (see `narrative.md`), exemplar selectors.
- **Layer 2: Orchestration**
  - `variants.py`: the 7 `FnVariant`s (§3). They only call `ctx.chat`, `ctx.embedder.embed` and `ctx.tools.record`. Each variant provides `estimate_fn(sample) -> list[CallEstimate]` for `lab estimate`.
  - `prepare.py`: description embeddings of the full pool (selection-independent).
  - `__init__.py`: `LESSON = LessonModule(id="structured-outputs-tool-calling", roles=frozenset({"generator", "embedder"}), dataset=SOURCE, default_sample=100, sample_seed=20261130, stratify=True, variants=[...], score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, prepare_version="1")`.
- **Layer 3: Adapters**: none new. Uses `HuggingFaceFiles`, `LiteLLMGateway`, `GatewayEmbedder`, `InMemoryVectorStore`.
- **Layer 4: Entrypoints**: registry entry in `lab/src/lab/lessons/__init__.py`. CLI unchanged.

## 9. Change requests

Contract: **none**. The contract already covers it: seven metrics, eight steps, grid 5×3, `validator`/`tool`/`retriever`/`document` kinds.

Lab framework (ids from `.planning/lab-extensions/spec.md`):
- **EXT-24 (blocking)**: OpenCode Go session header and quota stop; no live call works without it.
- **EXT-1 (blocking)**: reasoning-off aliases and the doctor reasoning probe. It replaces the former CR-L2.
- **EXT-8 (blocking for the selection-independent pool)**: `pctx.files` reads the full pinned files in `prepare`.
- **EXT-9 (non-blocking)**: prepare spend in `lab estimate`.
- **EXT-19 (non-blocking)**: `fmt_diag`, `differs` for the neutral accuracy sentences.
- Rejected: CR-L1 `pinned_sample_ids` (seeded exemplar selectors are used instead).
- No change: CR-L3. The existing strict-schema probe is used; the pre-flight confirms it tests enforcement, not only acceptance.

Infra: **INF-1** (reasoning off per deployment). `drop_params: false` is already set, so `response_format`, `tools` and `parallel_tool_calls` are never silently dropped.

## 10. Files Impacted

- **Create**: `lab/src/lab/lessons/structured_outputs_tool_calling/{__init__,dataset,schemas,validation,tools,parsing,scoring,metrics,variants,prepare,narrative}.py`; `lab/tests/lessons/structured_outputs_tool_calling/{test_dataset,test_validation,test_scoring,test_schemas,test_tools,test_narrative}.py`; `lab/tests/fixtures/datasets/structured-outputs-tool-calling/{BFCL_v3_simple.jsonl,BFCL_v3_multiple.jsonl,possible_answer_*.jsonl,ATTRIBUTION.md}` (≤ 5 rows per stratum, including `simple_61` and `multiple_2`); `lab/tests/fixtures/cassettes/structured-outputs-tool-calling/*` (≤ 5 samples per variant); `lab/tests/fixtures/results/structured-outputs-tool-calling/*.jsonl` (recorded `SampleRecord`s for `build_lesson` tests).
- **Modify**: `lab/src/lab/lessons/__init__.py` (registry), `lab/datasets.lock.toml` (pin + sha256), `lab/config/models.toml` (lesson role override only if needed), `lessons/structured-outputs-tool-calling.json` (written by `lab export` only), `lessons/catalog.json` (by `lab publish` only).

## 11. Testing & Verification Strategy

- **Unit (Layer 1), on real BFCL rows from the fixture:**
  - The loader reads JSON Lines from a `.json` file, maps `dict`/`float`/`tuple`/`any`, and drops non-strict-expressible samples with a reason.
  - Mangling round-trips every dotted name in the pool, and a collision raises.
  - The validator rejects `activity_level="lightly-active"` for `simple_61` with an enum message; it rejects `"70"` for an `integer`; it accepts `150` for a `float`.
  - `bfcl_match`: `simple_61` with `height=70` → correct; `height=5.10` → wrong; `multiple_2` choosing `country_info.largest_city` → wrong; an optional param omitted → correct; `"Brazil "` vs `"brazil"` → correct.
  - Distractors are deterministic per seed, exclude own names, 5 ⊂ 48.
  - The strict schema for `multiple_1` has `anyOf` with three `const` names, all props required, and `additionalProperties: false`.
  - Aggregates: `schema_violation_rate` never counts unparsed samples.
  - Each claim is true on a recorded results fixture, and false on a tampered copy.
- **Narrative**: `build_lesson(recorded results)` validates against the contract (8 steps, L5 chapter order, L15 at least one `in_production`, L21 code ≤ 40 lines). Every non-null step metric equals its variant's metric (E7). Every payload ≤ 120 chars and taken from records.
- **Replay**: `lab run structured-outputs-tool-calling --offline --sample 5` replays cassettes with zero network.
- **Live (manual)**: `lab doctor` (strict + reasoning probes), `lab estimate` ≤ $0.33, `lab run --sample 10` smoke, full run, `lab report` (CIs; check retries actually fire in `validate_retry`), `lab export`, contract check.
- **Realistic seed data**: the BFCL fixture rows above, the recorded results JSONL from the first live run.

## 12. Resolved questions (wave 2 review)

1. **Q1 Reasoning off:** resolved by decisions (reasoning off for every measured call). The provider parameter is found in infra pre-flight P1, set per deployment (INF-1) and asserted by the EXT-1 doctor probe.
2. **Q2 Strict `json_schema`:** no decision needed up front. Each `strict_validated` output records `json_schema_accepted`, and the doctor probe records enforcement. `build_lesson` picks step 4's wording from those recorded facts. C5 compares calls per request, so it holds or fails on data in both cases.
3. **Q3 Prices:** resolved by decisions ("Provider is OpenCode Go", "Cost metric"). Costs are at Go list prices and the prose says so; n = 100 fits the cap. If prices rise, `lab estimate` shrinks n instead of switching models.
4. **Q4 Second tool-loop call:** kept (honest loop cost).
5. **Q5 Pinning:** rejected in favour of seeded exemplar selectors.
