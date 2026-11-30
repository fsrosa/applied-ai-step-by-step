# Narrative: Structured outputs & tool calling

Storyboard for `narrative.py::build_lesson`. Prose is final-quality English. **No number here is a result.** Every number in body, badges and payloads is interpolated from `results` at export:

- `{v.m}` = `lab.authoring.fmt_metric(results, "<variant v>", "<metric m>")`, e.g. `{prompt_only.parse_failure_rate}`.
- `{diag.v.key}` = a diagnostic from `results.variants[v].diagnostics`, or a mean score computed from `results.variants[v].records` in `narrative.py` (pure: `retry_rate` = mean of `retried`, `shortlist_hit_rate` = mean of `shortlist_hit`). Formatted with `fmt_diag` (EXT-19).
- `{ex.v.<selector>}` = a payload preview from `lab.authoring.example(results, v, where=...)`, truncated to 120 chars with `truncate_payload`.
- `{n}` = `Measurement.sample_size`. `{n_dropped}` = samples excluded as non-strict-expressible.

Qualitative verbs ("drops", "costs more") appear only where a claim in `spec.md` §5 backs them. Metric hypotheses are hypotheses: the lab decides.

## Lesson header

- **id** `structured-outputs-tool-calling`, **title** "Structured outputs & tool calling", **level** intermediate, **minutes** 12.
- **summary** (≤ 240): "From \"reply in JSON\" to validated calls, strict schemas and a tool-calling loop, measured on real Berkeley Function Calling Leaderboard questions."
- **layout** 5 cols × 3 rows.
- **metrics** (chip order): Parse failures, Schema violations, Correct calls, Latency p50, Tokens / request, Cost / 1k requests, LLM calls / request.
- **goals**:
  1. "Why \"reply only with JSON\" breaks" → `prompt-and-pray`
  2. "What JSON mode does and does not guarantee" → `json-mode`
  3. "Validation with one retry as the correctness layer" → `validate-and-retry`
  4. "Provider-enforced strict schemas" → `strict-schema`
  5. "How a native tool-calling loop works" → `native-tool-calling`
  6. "Keeping large toolsets cheap with a shortlist" → `tool-shortlist`

## Shared scene vocabulary (grid 5 × 3, zero-based `col,row`)

| id | kind | label | default cell | notes |
|---|---|---|---|---|
| `question` | client | BFCL question | 0,1 | sublabel = exemplar sample id (e.g. `simple_61`) |
| `app` | service | App | 2,1 | sublabel changes per step |
| `llm` | llm | LLM | 4,1 | sublabel `via LiteLLM` |
| `validator` | validator | json.loads → Validator | 2,0 | label changes in step 3 |
| `function` | tool | diabetes_prediction | 2,2 | steps 1–4; real BFCL function name (19 chars) |
| `schema` | document | Strict JSON Schema | 4,0 | enters in step 4; label `Tool schemas` from step 5 |
| `tools` | tool | 5 tools | 2,2 | replaces `function` from step 5 (new id: the diff animates exit + enter) |
| `shortlist` | retriever | Tool shortlist | 4,2 | enters in step 7 |

Links keep ids across steps: `question-app` (arrow both), `app-llm` (both), `app-validator` (end, label `parse` → `validate`), `app-function` / `app-tools` (end), `llm-schema` (dashed, label `constrains`), `app-shortlist` (end, label `top 6`).

---

## Step 1 — `prompt-and-pray`

- **short** "Prompt & pray" · **chapter** problem · **variant** `prompt_only`
- **title** "\"Reply only with JSON\" is a wish, not a contract"
- **body**
  1. "BFCL question `simple_61`: *\"Predict whether a person with weight 150lbs and height 5ft 10in who is lightly active will get type 2 diabetes.\"* The app needs a call it can run: `diabetes_prediction(weight, height, activity_level)`."
  2. "The first version pastes the function spec into the system prompt, asks for JSON only, and calls `json.loads` on whatever comes back. On {n} real BFCL questions, **{prompt_only.parse_failure_rate}** of responses do not parse. The usual causes are a Markdown code fence, a sentence before the JSON, or a trailing remark."
  3. "Even when it parses, only {prompt_only.success_rate} of calls are correct: right function, right argument values."
- **callout** insight: "A prompt instruction shifts probabilities. It does not change what your parser accepts."
- **changes**: add "Function spec pasted into the system prompt"; add "json.loads on the raw response"
- **code** (python, caption "Prompt-only extraction", ~10 lines):
  ```python
  system = (
      "You can call these functions:\n"
      f"{json.dumps(functions, indent=2)}\n"
      'Reply ONLY with JSON: {"name": ..., "arguments": {...}}'
  )
  resp = await llm.ainvoke([("system", system), ("user", question)])
  call = json.loads(resp.content)  # raises on fences and preambles
  ```
- **in_production**: none.
- **metrics expected (hypotheses)**: highest parse failures of the lesson. Lowest tokens. 1.00 calls.
- **scene**
  - Entities: `question` (0,1, idle, sublabel `{exemplar.id}`); `app` (2,1, active, sublabel `prompt only`); `llm` (4,1, active); `validator` (2,0, **error**, label `json.loads`, badge `{prompt_only.parse_failure_rate} fail` tone bad); `function` (2,2, muted, label `diabetes_prediction`).
  - Links: `question-app` both; `app-llm` both; `app-validator` end, label `parse`; `app-function` end, style **muted**.
  - Flows: order 0 `ask` question→app request, payload = exemplar question (truncated); order 1 `prompt` app→llm request, label `reply only with JSON`; order 2 `answer` llm→app response, payload `{ex.prompt_only.parsed==False}.raw_text`; order 3 `parse` app→validator **error**, label = exemplar `parse_error` class (e.g. `JSONDecodeError`).
  - Exemplar selector: `simple_61` if `parsed == False` there, else the first `parsed == False` record.

## Step 2 — `json-mode`

- **short** "JSON mode" · **chapter** technique · **variant** `json_mode`
- **title** "JSON mode: always JSON, not always the call you need"
- **body**
  1. "`response_format={\"type\": \"json_object\"}` makes the provider emit syntactically valid JSON. Parse failures go from {prompt_only.parse_failure_rate} to **{json_mode.parse_failure_rate}**."
  2. "Syntax is not the spec, though. **{json_mode.schema_violation_rate}** of responses parse but break the function's own rules. Typical cases are an enum value that does not exist (`\"lightly-active\"`), a number sent as a string, or a required argument left out. `json.loads` accepts all of them, and the failure shows up one hop later."
- **callout** warning: "JSON mode guarantees a JSON object. Whether it is the object your function accepts is still up to the model."
- **changes**: update "Model constrained to valid JSON"; update "Parse failures {prompt_only.parse_failure_rate} → {json_mode.parse_failure_rate}" (≤ 80 chars after interpolation)
- **code** (python, ~6 lines):
  ```python
  json_llm = llm.bind(response_format={"type": "json_object"})
  call = json.loads((await json_llm.ainvoke(messages)).content)
  diabetes_prediction(**call["arguments"])
  # ValueError: activity_level 'lightly-active' is not one of [...]
  ```
  The comment shows the *class* of error. The real exemplar error message is quoted in the scene payload, not here.
- **metrics expected**: parse failures fall (C1); schema violations non-zero (C2); tokens ≈ step 1.
- **scene**: as step 1. `app` sublabel `JSON mode`. `validator` status **warning**, label `json.loads`, badges `{json_mode.parse_failure_rate} fail` (warning) and `{json_mode.schema_violation_rate} off-spec` (bad). Flows 0–2 as step 1. Order 3 `parse` app→validator response, label `valid JSON`. Order 4 `call` app→function **error**, label `off-spec argument`, payload = exemplar `arguments` with the violation (selector: `valid == False`). `app-function` style solid.

## Step 3 — `validate-and-retry`

- **short** "Validate & retry" · **chapter** technique · **variant** `validate_retry`
- **title** "Turn the function spec into a validator, and retry once with its errors"
- **body**
  1. "Each BFCL function already declares its contract: required arguments, types, enums. A small factory turns that spec into a Pydantic model, so the app checks the call before running it."
  2. "When validation fails, the app sends the model its own answer plus the validator's error, verbatim, and asks once more. The retry fired on {diag.validate_retry.retry_rate} of requests. Schema violations go from {json_mode.schema_violation_rate} to **{validate_retry.schema_violation_rate}**, and correct calls reach {validate_retry.success_rate}."
  3. "The price is the extra call: {validate_retry.llm_calls_per_request} calls and {validate_retry.latency_p50_ms} p50 per request."
- **callout** tip: "Send the validator's message back as is. *\"Input should be 'sedentary', 'lightly active', … \"* tells the model exactly what to fix."
- **changes**: add "Pydantic model generated from the function spec"; add "One retry with the validation error"; update "Validator replaces json.loads"
- **code** (python, ~25 lines): `build_validator(spec)` mapping BFCL types and enums via `pydantic.create_model` + `Literal[...]`, then the retry loop:
  ```python
  for attempt in range(2):
      resp = await json_llm.ainvoke(messages)
      call, errors = validate(resp.content, candidates)
      if not errors:
          break
      messages += [("assistant", resp.content),
                   ("user", f"Fix these errors and reply again:\n{errors}")]
  ```
- **in_production** (generic, author profile):
  1. "In extraction and agent systems I have shipped, the schema lives in one place, a Pydantic model or a BAML type. The provider schema, the validator and the retry prompt are all generated from it, so they cannot drift apart. Most of the extraction incidents I have debugged trace back to one of them being edited by hand."
  2. "One retry is usually enough. If the second attempt fails too, the useful move is a typed error the caller can handle, not a third attempt. A model that failed twice on the same input usually needs a better prompt or a different contract."
- **metrics expected**: violations fall (C3); calls/request > 1 (C4); latency p50 up slightly; success up.
- **scene**: `validator` label **`Validator`**, sublabel `from the function spec`, status active, badge `{validate_retry.schema_violation_rate} off-spec` (good if C3). `app` sublabel `validate + 1 retry`. Flows: 0 ask; 1 prompt; 2 answer (payload = first-attempt invalid output from a record where `attempts == 2`); 3 `check` app→validator **error**, label `enum violation` (from the record's violation); 4 `retry` app→llm request, label `retry + validation error`, payload = the record's violation message; 5 `fixed` llm→app response; 6 `call` app→function request, payload = final valid arguments (e.g. `{"weight": 150, "height": 70, "activity_level": "lightly active"}` if that is what the record holds).

## Step 4 — `strict-schema`

- **short** "Strict schema" · **chapter** technique · **variant** `strict_validated`
- **title** "Strict schemas move the contract into decoding"
- **body**
  1. "With `response_format` set to a strict JSON Schema built from the same spec, the provider is asked to constrain decoding: only the declared function names, only declared keys, only enum values. Optional parameters become nullable, because strict mode requires every key."
  2. "The validator and its single retry stay in place as a safety net. On this model, calls per request are {strict_validated.llm_calls_per_request} vs {validate_retry.llm_calls_per_request} with validation alone, and schema violations are {strict_validated.schema_violation_rate}."
  3. "Strict mode is a provider feature, and support varies by model and gateway. The validator is the part you own, and it keeps working when you switch models."
- **callout** insight: "Strict decoding prevents malformed output. The validator detects it. Production systems usually need both."
- **changes**: add "Strict JSON Schema in response_format"; update "Optional params are nullable"; update "Validator kept as a safety net"
- **code** (json, ~20 lines): the strict schema generated for `simple_61` (`name` const `diabetes_prediction`, `arguments` with `weight` integer, `height` integer, `activity_level` enum, `required` all, `additionalProperties: false`). This is derived from the dataset, not from a result, so it is safe to show verbatim.
- **in_production**: none (kept for steps 3 and 7).
- **metrics expected**: calls ≤ step 3 (C5); violations ≤ step 3 if the provider enforces; tokens up slightly (schema counted as input).
- **Alternate wording if `json_schema` is rejected or not enforced (Q2 in spec)**: paragraph 2 becomes "This provider accepted the schema but did not enforce it: the validator still caught {strict_validated.schema_violation_rate} …". This needs a claim change, decided after the doctor probe.
- **scene**: `schema` enters (4,0, document, label `Strict JSON Schema`, sublabel `from the function spec`, active). Link `llm-schema` dashed, label `constrains`, arrow none. `validator` status idle (safety net), badge `{diag.strict_validated.retry_rate} retried` (neutral). Flows: 0 ask; 1 prompt with label `+ strict schema`; 2 answer, payload = a valid exemplar call; 3 `check` app→validator response, label `passes`; 4 `call` app→function request.

## Step 5 — `native-tool-calling`

- **short** "Tool calling" · **chapter** technique · **variant** `native_tools_5`
- **title** "Native tool calling: the model picks the function"
- **body**
  1. "Now the app passes functions as `tools` and lets the model choose. BFCL question `multiple_2`, *\"What is the capital of Brazil?\"*, comes with `country_info.largest_city`, `country_info.capital` and `country_info.population`. We pad every request to 5 tools with functions from other BFCL questions."
  2. "The loop is: model returns a tool call, app validates it, app executes it, model gets the result and writes the answer. **BFCL `simple` and `multiple` functions are not executable**, so the executor returns a stub. Correctness is judged on the tool call, and the second model call measures what the loop costs."
  3. "Correct calls: {native_tools_5.success_rate}. One request now costs {native_tools_5.llm_calls_per_request} model calls and {native_tools_5.tokens_per_request} tokens."
- **callout** warning: "Tool results here are stubs. Latency and cost include the loop, but not a real API's response time."
- **changes**: add "Functions passed as tools, 5 per request"; add "Stub executor + second call for the answer"; remove "Function spec in the system prompt"
- **code** (python, ~20 lines): `llm.bind_tools(tools)`, inspect `resp.tool_calls[0]`, validate, `ToolMessage(stub_result, tool_call_id=...)`, second `ainvoke`.
- **metrics expected**: tokens and calls up vs step 4 (≈ 2 calls); parse failures = "no tool call" rate.
- **scene**: `question` sublabel `multiple_2`. `function` exits; `tools` enters (2,2, tool, label `5 tools`, sublabel `stub results`, active). `schema` label `Tool schemas`, sublabel `5 functions`. `validator` stays (idle). Flows: 0 ask (payload = question); 1 `prompt` app→llm, label `5 tools`; 2 `tool-call` llm→app response, payload = exemplar tool call (e.g. `country_info.capital({"country": "Brazil"})` if recorded); 3 `check` app→validator; 4 `execute` app→tools request, label `stub`; 5 `result` app→llm request, label `tool result`; 6 `final` llm→app response; 7 `reply` app→question response.

## Step 6 — `tool-sprawl`

- **short** "Tool sprawl" · **chapter** tradeoff · **variant** `native_tools_48`
- **title** "48 tools: every request pays for every tool"
- **body**
  1. "Real assistants accumulate tools. We pad the same requests to 48 functions (the 5 from the previous step plus 43 more). Every tool schema is sent on every call, so tokens per request go from {native_tools_5.tokens_per_request} to **{native_tools_48.tokens_per_request}**, and cost per 1,000 requests from {native_tools_5.cost_per_1k_usd} to {native_tools_48.cost_per_1k_usd}."
  2. "Correct calls move from {native_tools_5.success_rate} to {native_tools_48.success_rate} (95% intervals in the methodology note). Latency p50 is {native_tools_48.latency_p50_ms}."
  3. "Part of the repeated prefix is billed at the provider's cache-read rate ({diag.native_tools_48.cached_prompt_share} of prompt tokens were cached). That softens the bill but not the context the model has to read."
- **callout** insight: "Tool definitions are prompt tokens. A toolset grows linearly, and so does the cost of every turn."
- **changes**: update "5 → 48 tools per request"
- **code**: none (the diff is a number, not code).
- **metrics expected**: tokens ≥ 4× (C6); cost up (C7); latency up; accuracy neutral.
- **scene**: `tools` label `48 tools`, status **warning**, badge `{native_tools_48.tokens_per_request}` (warning). `schema` sublabel `48 functions`, badge `{native_tools_48.cost_per_1k_usd} / 1k` (bad). Flows as step 5; `prompt` label `48 tools`.

## Step 7 — `tool-shortlist`

- **short** "Shortlist" · **chapter** technique · **variant** `tool_shortlist_6`
- **title** "Shortlist the tools per request"
- **body**
  1. "Before calling the model, embed the question and retrieve the 6 most similar tool descriptions out of the 48. Only those are bound. The descriptions are embedded once, at startup."
  2. "The expected function made the shortlist for {diag.tool_shortlist_6.shortlist_hit_rate} of questions. When it misses, the model cannot pick the right tool, so that rate is a ceiling on correctness. Tokens per request drop to **{tool_shortlist_6.tokens_per_request}**, cost per 1,000 requests to {tool_shortlist_6.cost_per_1k_usd}, and correct calls are {tool_shortlist_6.success_rate}."
- **callout** tip: "Track the shortlist hit rate separately. A miss looks like a model mistake, but the model never had a chance."
- **changes**: add "Embedding index over 48 tool descriptions"; add "Top-6 tools bound per request"
- **code** (python, ~15 lines): embed the question, `index.search(vec, k=6)`, `llm.bind_tools([by_name[h.id] for h in hits])`.
- **in_production**:
  1. "On agent systems with large tool catalogues, I have put tool selection behind retrieval: embeddings over tool descriptions, sometimes hybrid with keyword search, plus a few tools that are always bound. The hit rate gets its own eval set, separate from end-to-end accuracy."
  2. "Tool descriptions become retrieval documents, and they deserve the same care: one clear sentence about when to use the tool, and no marketing copy."
- **metrics expected**: tokens < 50% of step 6 (C8); cost near step 5; calls ≈ step 5; success bounded by hit rate.
- **scene**: `shortlist` enters (4,2, retriever, label `Tool shortlist`, sublabel `top 6 by embedding`, active, badge `{diag.tool_shortlist_6.shortlist_hit_rate} hit` (info)). `tools` label `6 of 48 tools`, status active. Link `app-shortlist` end, label `top 6`. Flows: 0 ask; 1 `select` app→shortlist request, payload = question; 2 `picked` shortlist→app response, payload = the six names for the exemplar (from `output.shortlist`); 3 `prompt` app→llm label `6 tools`; 4 tool-call; 5 check; 6 execute; 7 result; 8 final.

## Step 8 — `recap`

- **short** "Recap" · **chapter** recap · **variant** `tool_shortlist_6` (same numbers as step 7)
- **title** "Recap: guarantees in layers"
- **body**
  1. "Each layer removes one class of failure. JSON mode removes parse failures ({prompt_only.parse_failure_rate} → {json_mode.parse_failure_rate}). The validator with one retry removes off-spec calls ({json_mode.schema_violation_rate} → {validate_retry.schema_violation_rate}). Strict schemas make the retry rare where the provider enforces them. A shortlist keeps a large toolset from inflating every request ({native_tools_48.tokens_per_request} → {tool_shortlist_6.tokens_per_request} tokens)."
  2. "Methodology: {n} BFCL v3 questions (half `simple`, half `multiple`), one pass per variant, temperature 0, through LiteLLM. Tool results are stubs. {n_dropped} questions whose functions cannot be expressed as a strict schema were excluded from every step."
- **callout** none.
- **changes**: none.
- **code**: none.
- **scene**: step 7's entities, all `idle` except `validator`, `schema` and `shortlist` (`active`), no flows except one end-to-end `request` order 0 question→app.

---

## Step / variant / metric summary

| Step | Chapter | Variant | Metrics expected to move (hypothesis) |
|---|---|---|---|
| prompt-and-pray | problem | prompt_only | baseline |
| json-mode | technique | json_mode | parse failures ↓ |
| validate-and-retry | technique | validate_retry | violations ↓, calls ↑, latency ↑ |
| strict-schema | technique | strict_validated | calls ≤, tokens ↑ slightly |
| native-tool-calling | technique | native_tools_5 | tokens ↑, calls ≈ 2 |
| tool-sprawl | tradeoff | native_tools_48 | tokens ↑↑, cost ↑ |
| tool-shortlist | technique | tool_shortlist_6 | tokens ↓↓, cost ↓ |
| recap | recap | tool_shortlist_6 | — |

`trace_url` per step: `traces.trace_url(...)` of the representative sample (null until the public Langfuse exists).

`provenance.notes` (built in `build_lesson` from results, not typed): pricing table version ("costs at OpenCode Go list prices"), sampling description (50 + 50, seed), `n_dropped`, the stub executor note, the distractor-pool description, and whether `json_schema` strict was accepted and enforced by the provider.
