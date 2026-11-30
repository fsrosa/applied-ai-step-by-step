# Lab framework change requests from lessons 6–8

Owner: the lab plan (`.planning/lab/spec.md`). This file collects the change requests raised by `langgraph-agent-hitl` (lesson 6), `multi-agent-supervisor-mcp` (lesson 7) and `production-gateway` (lesson 8), so the agent reconciling the lab plan can accept, amend or reject them in one place. None require a contract change. `decisions.md` wins on conflict.

| CR | Title | Needed by | Blocking |
|---|---|---|---|
| LCR-1 | Gateway expectations: a narrow, declared exception to E11/E12 | 8 | yes |
| LCR-2 | Gateway errors as data, without lab transport retries | 8 | yes |
| LCR-3 | Composite datasets and per-variant strata with per-stratum sample sizes | 8 | yes |
| LCR-4 | Derived slice variants | 7 | yes |
| LCR-5 | `prepare` lifespan (resources open for the whole run) | 6, 7 | yes |
| LCR-6 | Tool latency and kind in `ToolMeter` | 6 (minor), 7 | no |
| LCR-7 | Per-variant ordered, sequential execution | 8 | yes (cache step) |
| LCR-8 | `fmt_diag`, `fmt_param`, `differs`, Wilson half-width helpers | 6, 7, 8 | no |
| LCR-9 | Extra source digests (`LessonModule.source_paths`) | 7, 8 | no |
| LCR-10 | GitHub file dataset source with license check | 6, 7 | yes |
| LCR-11 | `agents` optional dependency extra | 6, 7 | yes |
| LCR-12 | Per-request non-streaming option (contingency) | 8 | only if V4 fails |
| LCR-13 | Per-lesson role overrides in `models.toml` (`guard` → `chat-small`) | 8 | no (config only) |

---

## LCR-1: Gateway expectations, a narrow and declared exception to E11/E12

**Current lab plan.** `Variant.gateway_features: frozenset[{"fallback", "cache"}]` downgrades E11 (`model_mismatch`) and E12 (`gateway_cache_hit`) to recorded diagnostics for the declaring variant (§4.1, §6.4, and the lesson 8 note in §7).

**Problem.** A bare feature flag is broader than lesson 8 needs, and it leaves four honesty gaps:
1. `"fallback"` accepts a response from **any** model, not only the configured backup. A misrouted call would pass silently.
2. Cost is computed from the resolved alias's price. A fallback answer must be priced at the model that actually served it, and a cache hit should cost $0, not the original tokens that LiteLLM may echo in `usage`.
3. Nothing ensures a reader of the exported JSON can tell which numbers come from deliberately broken demo aliases.
4. The flag can be set on any alias, including the lesson aliases that lessons 1–7 depend on.

**Proposed change** (replaces `gateway_features`; same intent, tighter):

```python
@dataclass(frozen=True)
class GatewayExpectations:
    fallback_to: frozenset[str] = frozenset()   # aliases whose upstream may serve this variant's calls
    cache: bool = False                         # this variant opts into the gateway cache
    errors_as_data: bool = False                # see LCR-2

class Variant(Protocol):
    ...
    gateway: GatewayExpectations = GatewayExpectations()   # default: strict
```

Rules:
- **Scope.** A non-default `GatewayExpectations` is allowed only when every alias the variant calls is in `models.toml [gateway_demo].aliases` (`chat-resilient`, `demo-broken-primary`, `demo-slow-primary`) or is a role-mapped alias used without expectations (e.g. the classifier on `chat-small`, which stays strict). Otherwise the module fails at load. The calls are checked per call, so the classifier's `chat-small` calls keep full E11/E12 strictness inside a lesson 8 variant.
- **E11.** A call whose served model ≠ the alias's resolved upstream passes only if the served model equals the resolved upstream of an alias in `fallback_to`, **and** the gateway reports `attempted_fallbacks ≥ 1`. Any other mismatch stays a blocking E11.
- **E12.** A cache hit passes only if `cache=True` **and** the request carried the lab-generated namespace `l8-<config_hash>` (the lab adds it, not the variant). A hit on any other variant, or with a foreign namespace, stays a blocking E12.
- **Pricing.** `cost(call) = price(served_model) × usage`. A cache hit has cost 0 and `cache_hit=True`; its echoed usage is kept for diagnostics only. `x-litellm-response-cost` is recorded as a cross-check, and a > 5% disagreement is a warning in `lab report`.
- **Capture.** `CallRecord` gains `gateway: GatewayInfo | None = {served_model, attempted_fallbacks, cache_hit, cache_key, response_cost_usd, deployment_id}` from `response.model` and the `x-litellm-*` headers (verified names in lesson 8 todo V1). `upstream_model` keeps meaning the alias's resolved model.
- **Provenance.**
  - `provenance.models` lists every **served** upstream (so the backup appears).
  - The lab appends one generated note per variant with expectations, for example `"fallback, slow_fallback: primary deliberately unreachable (demo alias); answers served by muse-wonder-1.0"` or `"exact_cache: gateway cache opted in on a replayed stream with seeded repeats"`.
  - The authored narrative cannot remove these notes; build_lesson keeps `provenance` unchanged, as today.
- **Config hash.** `GatewayExpectations` and the demo alias api_base env values (hashed, not stored) are part of `RunConfig`.

**Tests.** Every rule above as an export-check unit test: a fallback to an undeclared model gives E11; a cache hit without the namespace gives E12; a demo alias without expectations is still strict; a non-demo alias with expectations fails at load; a cache hit is priced at $0; the backup is priced at backup rates.

## LCR-2: Gateway errors as data, without lab transport retries

**Current lab plan.** Transport retries on 429/5xx/connect/timeout up to `max_attempts=4`. Exhausted attempts make the sample `transport_error`, which is excluded from metrics, and the run aborts above 5%.

**Problem.** In lesson 8 these errors are the measurement. Retrying a refused connection four times measures the lab's backoff, not the gateway. Excluding the samples would print 100% availability over zero samples, and the health abort would stop the run.

**Proposed change.**
- `ChatGateway.complete(req, *, on_error: Literal["raise", "return"] = "raise") -> ChatResult | ChatError`. `ChatError = {status: int | None, type: "connection" | "timeout" | "rate_limit" | "server" | "guardrail" | "client", message (truncated to 200 chars), latency_ms, gateway: GatewayInfo | None}`.
- `on_error="return"` is allowed only in variants with `GatewayExpectations.errors_as_data=True` (scope rule of LCR-1). For those calls: **one attempt, no lab retries**. The error is recorded as a `CallRecord(kind="chat", error=ChatError)` with zero usage and zero cost. Its latency counts in `wall_ms` (nothing goes to `excluded_ms`).
- The sample status stays `ok` (the variant returned an output). The transport-error rate and abort threshold therefore do not apply to these calls, while a *raised* error in the same variant still does.
- HTTP 400 from a guardrail is `type="guardrail"` (detected from the LiteLLM guardrail error body). Other 4xx are `client` and remain crashes unless returned.

**Tests.** A refused connection gives one attempt, `ChatError(type="connection")`, sample `ok`; a guardrail 400 gives `type="guardrail"`; a non-declared variant still retries and excludes.

## LCR-3: Composite datasets and per-variant strata with per-stratum sample sizes

**Problem.** Lesson 8 has two populations (a replayed traffic stream and a labelled guard evaluation set) built from two datasets. The lab assumes one `DatasetSource` with one `DatasetInfo`, and one sample size per lesson.

**Proposed change.**
- `DatasetSource.infos: Sequence[DatasetInfo]` (the single `info` stays as a one-element shorthand). Each info is fetched, licence-checked and locked separately and appears in `provenance.datasets` with its own `sample_size`.
- `Variant.strata: frozenset[str] | None` (None = all) restricts which samples a variant runs.
- `LessonModule.default_sample: int | Mapping[str, int]` per stratum. `--sample` applies per stratum with the prefix property kept per stratum. `Measurement.sample_size` = the number of samples the variant ran.

**Tests.** The prefix property per stratum; a variant restricted to `traffic` never sees `guard_eval` samples; provenance shows both datasets with their sizes.

## LCR-4: Derived slice variants (lesson 7)

`LessonModule.slices: Sequence[Slice(id, parent, strata)]`. A slice is aggregated from the parent variant's records filtered by stratum. It gets its own `VariantResult` (`sample_size` = slice n, diagnostics, CIs), can be referenced by `Step.measurement.variant`, and E7 verifies it like a variant. It makes no extra LLM calls. Workaround if declined: run separate variants per stratum (+100% cost for the sliced variants), rejected.

## LCR-5: `prepare` lifespan (lessons 6, 7)

`prepare` may return an async context manager. Its resources (a Postgres checkpointer pool in lesson 6, four persistent MCP stdio sessions in lesson 7) stay open for the whole variant run and are closed on completion, abort or crash. Workaround if declined: open per sample, which adds 20–50 ms (Postgres) or process start-up (MCP) to every task's latency; rejected.

## LCR-6: Tool latency and kind in `ToolMeter` (lessons 6, 7)

`ToolMeter.record(name, latency_ms=None, kind=None)`; `ToolMeteringCallback` times `on_tool_start` → `on_tool_end`. `tool_calls_per_task()` counts model-requested calls. A pooled `tool_ms_p50` aggregator is added to the standard aggregators.

## LCR-7: Per-variant ordered, sequential execution (lesson 8)

**Problem.** The lab runs samples interleaved across variants with bounded concurrency (default 4). The exact-cache measurement needs requests in stream order, one at a time: a hit then happens if and only if the prompt appeared earlier, and two concurrent first requests for the same prompt cannot both miss. Fallback latency must also not be load-confounded on the backup.

**Proposed change.** `Variant.execution: Literal["default", "ordered"]`. `ordered` runs that variant's samples in dataset order with concurrency 1, after all other variants of the same lesson have finished (no cross-variant interleaving). The mode is recorded in `RunConfig` (it affects latency). Resume restarts at the first missing sample, in order. For an ordered cache variant, resume is refused and the variant re-runs from the start under a new namespace, so the hit pattern stays exact.

## LCR-8: Prose helpers for diagnostics and parameters (lessons 6, 7, 8)

- `fmt_diag(results, variant, key)`: formats a value from `VariantResult.diagnostics` with a declared format, for numbers that are not chip metrics (leak counts, TTFT, misroute rate).
- `fmt_param(results, variant, key)`: formats a variant param (e.g. a timeout of 2 s, a turn budget of 12), so configuration constants in prose cannot go stale.
- `differs(results, a, b, metric)`: compares Wilson intervals and returns "changes from X to Y" or "X versus Y, inside the noise at n=…".
- `wilson_halfwidth(results, variant, metric)` for recap sentences.
- E5–E7 treat these outputs as result-derived numbers.

## LCR-9: Extra source digests (lessons 7, 8)

`LessonModule.source_paths: Sequence[str]` (repo-relative) is folded into `variant_source_digest`, so editing an MCP server (lesson 7), `infra/litellm/config.yaml` or `infra/litellm/guardrails/lesson8_guards.py` (lesson 8) without a `version` bump raises E2.

## LCR-10: GitHub file dataset source with license check (lessons 6, 7)

`GitHubFiles(repo, commit, paths, extract=None)` fetches raw files at a pinned commit and verifies the SPDX id with the GitHub license API **at that commit**. It supports zip extraction into the dataset cache with sha256 locking, and never executes downloaded code (lesson 6 parses τ-bench task files through an AST whitelist).

## LCR-11: `agents` optional dependency extra (lessons 6, 7)

`lab[agents]`: `langgraph`, `langgraph-checkpoint-postgres`, `langgraph-checkpoint-sqlite`, `psycopg[binary,pool]`, `mcp`, `langchain-mcp-adapters`. Versions are pinned in `uv.lock`; the versions checked on PyPI on 2026-11-30 are in the lesson specs.

## LCR-12: Per-request non-streaming option (lesson 8, contingency)

Only needed if V4 fails, i.e. LiteLLM's streaming iterator hook cannot replace content. `ChatRequest.stream: bool = True`. With `False`, TTFT is `None` and latency is the full response time. Allowed only in variants with gateway expectations (it changes what latency means), and recorded in `RunConfig`.

## LCR-13: Per-lesson role overrides (lesson 8)

`models.toml` supports `[lessons.<id>.roles]` overrides. Lesson 8 maps role `guard` → `chat-small` and role `generator` per variant to a demo alias. The latter goes through `ChatRequest.alias` from variant params, validated against `[gateway_demo].aliases`. If per-lesson overrides already exist in the lab plan, this is config only.
