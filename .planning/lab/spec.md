---
state: confirmed
complexity: complex
ticket: N/A
branch: main
---

# Specification: Lab Framework

## 1. Summary & Goals

`lab/` is the Python (uv, 3.12) project that **measures** each lesson and **exports** `lessons/<id>.json`. For every lesson it runs each step's *variant* (e.g. prompt-only vs JSON mode vs strict schema + retry) over a seeded sample of a public dataset, through the LiteLLM gateway, logs traces to Langfuse, caches every per-sample record on disk, aggregates metrics with pure derivers, and builds a `lesson_contract.Lesson` that combines authored narrative and scenes with measured numbers and provenance. The site only replays these files.

This plan covers the **framework only**: the lesson module interface (extension points), the runner, measurement methodology, caching, budget guard, adapters (gateway, Langfuse, datasets, embeddings, vector/keyword stores), export, catalog publish, and testing. Lesson-specific content (prompts, scoring details, scenes, prose) is planned later by lesson planners on top of this framework. §9 shows how lesson 1 maps onto it, as the pattern to copy.

Goals:
- **Every displayed number is measured.** Export refuses a lesson whose step metrics differ from the cached measurements of the step's variant (§6.4), and `placeholder=false` is only possible when every variant run was live.
- **Export is reproducible without network.** `lab export` reads only the on-disk run cache; it never calls an LLM.
- **Offline-first.** Everything (framework and lessons) is testable with no API key and no network: a fake gateway for unit/integration tests, recorded cassettes for lesson tests, and CI runs with sockets disabled.
- **Budget-safe.** The project has a hard cap of **US$ 5.00 total across all lesson runs** and a default cap of **US$ 0.50 per lesson run** (`.planning/decisions.md`). Cost is estimated before a run and projected during it; every paid call (measured, warmup, doctor probe, prepare, judge) is appended to a committed spend ledger, and a run aborts before it would exceed either the per-run cap or what is left of the total. Runs are resumable.
- **Honest sample sizes.** Samples are small to fit the budget. Every lesson states its `n` (contract `Measurement.sample_size`, `DatasetRef.sample_size`), and `lab report` shows confidence intervals so narratives do not claim noise.
- **Infra-agnostic.** The lab depends on ports (interfaces) for chat, embeddings, rerank, vector and keyword search, tracing and datasets. Where embeddings/rerank are served is an adapter choice made in configuration (the infra plan's choice, both behind LiteLLM, is the default; lesson code never changes).

Non-goals: lesson content; any service the site calls (there is none); FastAPI (not needed by the framework; a lesson may add one, e.g. lesson 8); Docker Compose (`.planning/infra/spec.md`).

Inputs this plan conforms to: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding), `.planning/lesson-contract/spec.md` (state: confirmed) and the implemented `contract/` package, `.planning/infra/spec.md` (state: confirmed), `contract/fixtures/structured-outputs-tool-calling.example.json`, `lessons/catalog.json`.

---

## 2. Layered Architecture Plan (Inside-Out)

All paths are relative to the repo root. `lab/src/lab/` is abbreviated `L/`.

### Layer 1: Derivers (pure, no I/O, no clock, no randomness without an explicit seed)

| Module | Responsibility |
|---|---|
| `L/domain/types.py` | Frozen Pydantic records: `Usage`, `CallRecord`, `SampleRecord`, `RunConfig`, `RunManifest`, `VariantResult`, `LessonResults`, `MeasuredStep`, `Price`, `PricingTable`, `BudgetEstimate`. JSON-serializable (they are the cache format). |
| `L/domain/stats.py` | `percentile(values, q)` (linear interpolation, numpy "linear"/Hyndman-Fan type 7), `mean`, `wilson_interval(successes, n, z=1.96)`, `bootstrap_ci(values, stat, seed, n_resamples=2000)`. Empty input → `None`, never raises. |
| `L/domain/cost.py` | `call_cost(usage, price) -> float` (input, cached-input, output per 1M tokens); `request_cost(calls, pricing, roles) -> float`; `cost_per_1k(records, pricing, roles) -> float`. Unknown model → `PricingMissing` issue, not silent 0. |
| `L/domain/retrieval_metrics.py` | `recall_at_k(retrieved, relevant, k)`, `mrr(retrieved, relevant)`, `hit_rate_at_k`, `ndcg_at_k`. Defined for empty relevant sets (returns `None`, excluded from means). |
| `L/domain/aggregate.py` | `MetricSpec` + standard aggregator factories (§5.3) and `aggregate_variant(records, specs, ctx) -> dict[metric_id, float \| None]`. Values rounded to 6 decimals for stable diffs. |
| `L/domain/metric_defs.py` | Factories returning contract `MetricDef`s with canonical ids/format/better (`latency_p50()`, `cost_per_1k()`, …); lessons may override `label`/`description`. |
| `L/domain/sampling.py` | `select_sample(samples, n, seed, stratify) -> list[S]`: deterministic seeded permutation (per stratum, round-robin interleaved); **the first n of the permutation**, so growing `n` reuses every cached sample. |
| `L/domain/hashing.py` | `canonical(obj) -> bytes` (sorted-keys JSON), `config_hash(RunConfig) -> str` (sha256, 16 hex), `request_hash(ChatRequest) -> str`. |
| `L/domain/budget.py` | `estimate_run(plan, pricing, safety_factor, use_list_prices=False) -> BudgetEstimate` (current billed prices by default; `use_list_prices` shows what the run would cost once a temporary discount ends); `project_spend(done_cost, done_n, remaining_n) -> float`; `ledger_total(entries) -> float`; `budget_decision(amount, run_spent, ledger_total, limits) -> Proceed \| Abort(reason)` with `limits = {max_usd, total_max_usd, max_tokens}`: abort if `run_spent + amount > max_usd` or `ledger_total + amount > total_max_usd` (the reason names which cap). |
| `L/domain/scheduling.py` | `interleave(variant_ids, sample_ids, seed) -> list[(variant_id, sample_id)]`: seeded round-robin order so variants share the same provider-load window (§5.6). |
| `L/domain/models.py` | `upstream_id(litellm_model: str) -> str`: strips the provider prefix that `/model/info` reports (`openai/deepseek-v4.1-flash` → `deepseek-v4.1-flash`, `huggingface/BAAI/bge-reranker-base` → `BAAI/bge-reranker-base`). This is the id used for pricing keys and `ModelRef.name`. |
| `L/domain/provenance.py` | `build_provenance(manifests, datasets, pricing_version, notes) -> Provenance`. Placeholder rule: `placeholder = any(m.mode != "live" for m in manifests)`. `run_date` = latest manifest `finished_at` date; `lab_commit` = the shared commit (mixed commits is an issue, §6.4). |
| `L/domain/verification.py` | `verify_measured_numbers(lesson, results) -> list[LabIssue]`; `check_claims(claims, results) -> list[LabIssue]`; `staleness_issues(manifests, current_hashes, source_digests) -> list[LabIssue]`; `run_health_issues(variant_results, thresholds) -> list[LabIssue]`. |
| `L/domain/traces.py` | `representative_sample(records) -> SampleRecord \| None` (ok sample whose wall latency is closest to p50, ties by sample order); `trace_url(public_base, project_id, trace_id) -> str \| None` (returns `None` unless `public_base` starts with `https://`). |
| `L/domain/catalog_ops.py` | `set_status(catalog, lesson_id, status) -> Catalog` (unknown id → issue). |
| `L/domain/issues.py` | `LabIssue(code, message, variant: str \| None)`, code constants (§6.4). |

### Layer 2: Orchestration

| Module | Responsibility |
|---|---|
| `L/lesson_api.py` | Public extension API: `LessonModule`, `Variant`, `DatasetSource`, `DatasetInfo`, `MetricSpec`, `Claim`, `Scores` (§4). No logic. |
| `L/ports.py` | Protocols: `ChatGateway`, `Embedder`, `Reranker`, `VectorStore`, `KeywordIndex`, `Tracer`, `DatasetFetcher`, `ResultStore`, `SpendLedger`, `Clock`, `GitInfo`, `ContractIO` (§4.3). |
| `L/orchestration/context.py` | `RunContext` (what a variant sees), `MeteredGateway` (wraps a `ChatGateway` and the embed/rerank ports; records each call into the current sample's recorder, tags role, prices it, appends it to the spend ledger, and refuses new calls once `budget_decision` says abort), `ToolMeter`, `PrepareContext`. Doctor probes, warmup and prepare calls go through the same metered path, so every paid call counts against the caps. |
| `L/orchestration/runner.py` | `run_lesson(lesson, opts, deps) -> RunSummary`: resolve config → load dataset → select sample → per-variant config hash → skip cached samples → budget pre-check → warmup → interleaved bounded-concurrency execution → score (pure) → append `SampleRecord` → live projection/abort → manifest. Resumable. |
| `L/orchestration/retry.py` | Transport retry policy (429/5xx/timeout/connection): exponential backoff with jitter (seeded), max attempts from config; time spent in failed attempts and backoff is reported as `excluded_ms`. |
| `L/orchestration/estimate.py` | `estimate_lesson(lesson, opts, deps) -> BudgetEstimate` (no network beyond dataset cache). |
| `L/orchestration/export.py` | `export_lesson(lesson, deps, opts) -> ExportReport`: load runs for current config hashes → health/staleness/commit checks → aggregate → `LessonResults` → `check_claims` → `lesson.build_lesson(results)` → `verify_measured_numbers` → provenance identity check → `canonical_json` → write → contract check for that file. |
| `L/orchestration/publish.py` | `publish_lesson(id, status, deps)`: precheck file exists + `placeholder == false` → `set_status` → write canonical catalog → contract check → restore previous catalog bytes on failure. |
| `L/orchestration/datasets.py` | `fetch(lesson)`, `verify(lesson)`, `lock(lesson)`: download via fetcher, verify sha256 against `lab/datasets.lock.toml`, verify license against source metadata, refuse gated/private sources. |
| `L/orchestration/doctor.py` | Environment checks: gateway reachable, every configured alias resolves (`/model/info`) to the `expected_upstream` in `models.toml`, pricing covers every resolved upstream model and is not older than 30 days, Langfuse auth, pgvector extension. Paid capability probes per alias (streaming usage, `json_schema` strict, tools, seed) run only with `--probe`, through the metered (ledgered) path. Each check reports `ok \| skipped (not configured) \| fail`. |

### Layer 3: Side Effects & Adapters

| Module | Responsibility |
|---|---|
| `L/adapters/settings.py` | `pydantic-settings` for env (§8) + loader for `lab/config/*.toml`. |
| `L/adapters/litellm_gateway.py` | `LiteLLMGateway(ChatGateway)`: `openai.AsyncOpenAI(base_url=LITELLM_BASE_URL)`; always streams with `stream_options={"include_usage": true}`; measures TTFT and latency with `time.perf_counter_ns()`; assembles content and tool-call deltas; returns `ChatResult`. Also `model_info()` via `GET /model/info`. Sends the W3C `traceparent` of the current sample span (§6.6). Captures `x-litellm-response-cost` (cross-check only) and the cache-hit header (E12), plus `response.model` (E11). |
| `L/adapters/replay_gateway.py` | `ReplayGateway` (cassette lookup by `request_hash`; miss → `CassetteMiss` error, never network) and `RecordingGateway` (wraps live, writes cassettes incl. recorded timings and usage). |
| `L/adapters/fake_gateway.py` | `FakeGateway`: scripted responses (callable or queue) with synthetic usage/timings; used by framework tests and pre-API-key development. |
| `L/adapters/langchain_model.py` | `GatewayChatModel(BaseChatModel)`: LangChain chat model whose `_agenerate` goes through the `MeteredGateway` (so LangChain, LangGraph and Ragas calls are metered, traced, cached and replayable). Supports `bind_tools` (via `convert_to_openai_tool`) and `with_structured_output(method="json_schema" \| "function_calling" \| "json_mode")`. Plus `ToolMeteringCallback` (counts `on_tool_start`). |
| `L/adapters/embeddings.py` | `GatewayEmbedder` (LiteLLM `/embeddings`, alias from role `embedder`; infra maps `embed` to `bge-m3`, **1024 dims**; the dimension is read from the first response and asserted against `models.toml`) and `HashEmbedder` (deterministic fake for tests, also 1024 dims). Both record a `CallRecord(kind="embed")`. An in-process embedder is a future implementation of the same port, not planned (infra rejected it: it bypasses gateway traces and cost). |
| `L/adapters/rerank.py` | `GatewayReranker` (LiteLLM `/rerank`, infra routes the `rerank` alias to a TEI CPU container), `TeiReranker` (direct `TEI_RERANK_URL/rerank`, the infra-documented fallback if the LiteLLM↔TEI adapter misbehaves), `FakeReranker`. |
| `L/adapters/memory_store.py` | `InMemoryVectorStore` (numpy cosine; tests and small indexes like 48 tool descriptions). |
| `L/adapters/pgvector_store.py` | `PgVectorStore` (psycopg 3 + `pgvector`): `ensure_collection(name, dim)`, `upsert`, `search(vector, k, filter)`. Table per collection, namespaced `lab_<lesson>_<collection>`; DDL idempotent (`CREATE EXTENSION IF NOT EXISTS vector`). Extra `retrieval`. |
| `L/adapters/bm25_index.py` | `Bm25Index(KeywordIndex)` via `rank_bm25` (in-memory). BM25 is computed in the lab (decided); pgvector stays plain Postgres. Extra `retrieval`. |
| `L/adapters/langfuse_tracer.py` | `LangfuseTracer(Tracer)` (Langfuse Python SDK **v5**, OTel-based, against the Langfuse **v4** server; spans per sample, deterministic trace ids) and `NoopTracer` (used when keys are absent or `--no-trace`). |
| `L/adapters/spend_ledger.py` | `JsonlSpendLedger(SpendLedger)`: append-only `lab/spend.jsonl` (**committed**, never touched by `lab cache prune`), one line per batch of paid calls: `{ts, lesson, variant, config_hash, kind: run \| warmup \| doctor \| prepare \| judge, mode, usd, prompt_tokens, completion_tokens, pricing_version}`; flushed with fsync per batch so a crash cannot lose spend. A run holds `lab/.cache/run.lock` so two runs cannot race on the ledger. |
| `L/adapters/hf_dataset.py` | `HuggingFaceFiles(DatasetSource helper)`: `huggingface_hub.hf_hub_download(repo_id, filename, repo_type="dataset", revision=<pinned sha>)` into `lab/.cache/datasets/`; reads card license + `gated` via `HfApi().dataset_info(...)` once and stores `meta.json`. `HttpFiles` for non-HF sources (url + sha256). |
| `L/adapters/result_store.py` | `FsResultStore(ResultStore)`: `lab/.cache/runs/<lesson>/<variant>/<config_hash>/{manifest.json, samples.jsonl}`; append-only JSONL with fsync per batch; `artifacts/` for `prepare` outputs. |
| `L/adapters/git.py` | `head_commit()`, `is_dirty(paths=("lab/", "contract/"), exclude=("lab/spend.jsonl",))` via `git` subprocess. The ledger is excluded because every run appends to it; otherwise the run after any run would count as dirty. |
| `L/adapters/contract_io.py` | Write `lessons/<id>.json` (bytes from `lesson_contract.canonical_json(lesson)`), read `lessons/catalog.json` with `Catalog.model_validate_json` and write it with `canonical_json(catalog)`, validate in-process with `lesson_contract.validate_repository(Path("lessons"))` (no schema freshness; implemented, CR3). |
| `L/authoring.py` | Results-aware helpers on top of `lesson_contract.authoring`. Names deliberately differ from the contract helpers (the contract already has `measured(variant, sample_size)`), so a narrative module can import both: `measured_step(results, variant_id) -> MeasuredStep` (metrics dict + `Measurement` + `trace_url`), `fmt_metric(results, variant_id, metric_id) -> str` (delegates to `lesson_contract.authoring.format_value`, CR2, so prose and site chips render identically), `example(results, variant_id, where) -> SampleRecord`, `truncate_payload(text, 120)`. |

### Layer 4: Presentation & Entrypoints

| Module | Responsibility |
|---|---|
| `L/cli.py` | Typer app `lab` (§7). Thin: parse → build deps (live / replay / fake) → call orchestration → render tables (rich) → exit code. |
| `L/lessons/__init__.py` | `REGISTRY: dict[str, LessonModule]` built by explicit imports (no entry-point magic). Lesson id `a-b-c` lives in package `lessons/a_b_c/`. |
| `Makefile` | Targets `lab-test`, `lab-check` (ruff, mypy, pytest offline), `lab-budget` (prints the spend ledger total vs caps). |
| `.github/workflows/lab.yml` | `make lab-check` on changes to `lab/**`, `contract/src/**`, `contract/pyproject.toml`, `lessons/**`, the workflow. Runs alongside `contract.yml`; neither depends on the other. |

Business rules live only in Layer 1. Variants (Layer 2 code supplied by lessons) only do I/O through `RunContext`; their `score` functions are Layer 1.

---

## 3. Project Layout

```text
lab/
  pyproject.toml            # name "lab", requires-python ">=3.12,<3.13", script lab = "lab.cli:app"
  .python-version           # 3.12
  README.md                 # how to run, offline vs live, adding a lesson
  config/
    models.toml             # roles -> aliases; alias -> expected upstream id, capabilities, rpm
    pricing.toml            # versioned prices per upstream model id
    lab.toml                # defaults: concurrency, timeouts, retries, budget, warmup, thresholds
  datasets.lock.toml        # pinned dataset revisions + file sha256 (written by `lab datasets lock`)
  spend.jsonl               # committed, append-only spend ledger (US$ 5 total cap is enforced against it)
  src/lab/
    __init__.py  cli.py  lesson_api.py  ports.py  authoring.py
    domain/        types.py stats.py cost.py retrieval_metrics.py aggregate.py metric_defs.py
                   sampling.py hashing.py budget.py scheduling.py models.py provenance.py verification.py
                   traces.py catalog_ops.py issues.py
    orchestration/ context.py runner.py retry.py estimate.py export.py publish.py datasets.py doctor.py
    adapters/      settings.py litellm_gateway.py replay_gateway.py fake_gateway.py langchain_model.py
                   embeddings.py rerank.py memory_store.py pgvector_store.py bm25_index.py
                   langfuse_tracer.py spend_ledger.py hf_dataset.py result_store.py git.py contract_io.py
    lessons/
      __init__.py                       # REGISTRY
      <lesson_id_underscored>/          # one package per lesson (planned by lesson planners)
        __init__.py   # LESSON = LessonModule(...)
        dataset.py    # DatasetSource + Sample model (adapter-backed loader, pure parsing)
        variants.py   # one Variant per measured step
        scoring.py    # pure: score(sample, output) -> Scores
        metrics.py    # METRICS: list[MetricSpec]
        narrative.py  # pure: build_lesson(results) -> Lesson; CLAIMS
  tests/
    conftest.py               # socket disabled by default; builders for records/results
    unit/                     # Layer 1 derivers
    integration/              # runner/export/publish with FakeGateway + tmp repo tree
    adapters/                 # gateway SSE parsing (respx), cassette round-trip, result store
    toy_lesson/               # minimal 3-step LessonModule used by framework tests
    lessons/<lesson_id>/      # per-lesson tests (cassette replay, build_lesson validity)
    fixtures/
      cassettes/<lesson_id>/<request_hash>.json   # at most 5 samples per variant (decided)
      datasets/<lesson_id>/   # tiny subsets, only when the license allows redistribution (+ ATTRIBUTION.md)
      results/<lesson_id>/    # recorded SampleRecord JSONL for build_lesson tests
  .cache/                     # gitignored (already in .gitignore)
```

Dependencies (`lab/pyproject.toml`):
- Core: `lesson-contract` (path dependency, `[tool.uv.sources] lesson-contract = { path = "../contract", editable = true }`), `pydantic>=2.9,<3`, `pydantic-settings`, `openai`, `httpx`, `langchain-core`, `langchain-openai`, `langgraph`, `langfuse>=5,<6` (SDK v5 needs a Langfuse server ≥ 4.59; infra pins v4.88.0), `numpy`, `huggingface_hub`, `tiktoken` (estimates only), `typer`, `rich`.
- Optional extras: `retrieval` = `psycopg[binary]>=3.2`, `pgvector`, `rank-bm25`; `eval` = `ragas` (RAG metrics, lessons 2 and 9) and `deepeval` only if the lesson 4 plan chooses it (decided per lesson). No torch/ONNX in the lab venv.
- Dev group: `pytest`, `pytest-asyncio`, `pytest-socket`, `respx`, `ruff`, `mypy`.
- CI installs all extras so adapters type-check and offline tests cover them.

---

## 4. Lesson Module Interface (extension points)

### 4.1 Public API (`L/lesson_api.py`)

```python
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Generic, Literal, Protocol, TypeVar
from pydantic import BaseModel
from lesson_contract import Lesson, MetricDef

JSON = None | bool | int | float | str | list["JSON"] | dict[str, "JSON"]
Scores = Mapping[str, float | bool | None]        # e.g. {"parsed": True, "correct": False}

class Sample(Protocol):
    @property
    def id(self) -> str: ...                      # stable across dataset revisions
    @property
    def stratum(self) -> str: ...                 # "" when not stratified

S = TypeVar("S", bound=Sample)                    # frozen pydantic model
O = TypeVar("O", bound=BaseModel)                 # variant output; cached as JSON
R = TypeVar("R")                                  # resources from prepare (index handles, tool catalog)

@dataclass(frozen=True)
class DatasetInfo:
    name: str                  # -> provenance.datasets[].name
    url: str                   # https, -> provenance.datasets[].url
    license: str               # SPDX id, verified against source metadata at fetch
    revision: str              # pinned commit/sha; part of config hash
    subset: str | None         # human description, e.g. "simple + multiple (sampled)"
    redistributable: bool      # may tiny fixture subsets be committed to the repo

class DatasetSource(Protocol[S]):
    info: DatasetInfo
    async def load(self, fetcher: "DatasetFetcher") -> Sequence[S]: ...   # parsing is pure; fetcher does I/O

class Variant(Protocol[S, O, R]):
    id: str                    # contract id; equals Step.measurement.variant
    version: str               # bump on any prompt/logic change -> new config hash
    params: Mapping[str, JSON] # e.g. {"n_tools": 48}; part of config hash
    output_type: type[O]
    expected_calls: float      # budget pre-estimate (LLM calls per sample)
    gateway_features: frozenset[Literal["fallback", "cache"]]  # default frozenset(); lesson 8 only (§6.4 E11/E12)
    async def run(self, sample: S, ctx: "RunContext", resources: R) -> O: ...
    # Contract: lesson-semantic failures (bad JSON, KeyError downstream) are RETURNED in O, not raised.
    # Raising = crash (framework bug or lesson bug), blocks export.

@dataclass(frozen=True)
class MetricSpec:
    definition: MetricDef                                              # contract model
    aggregate: Callable[[Sequence["SampleRecord"], "AggregationContext"], float | None]

@dataclass(frozen=True)
class Claim:
    """A qualitative statement the narrative makes; export fails if it does not hold."""
    description: str                                                   # "JSON mode lowers parse failures"
    holds: Callable[["LessonResults"], bool]

@dataclass(frozen=True)
class LessonModule(Generic[S, O, R]):
    id: str                                    # catalog/lesson id
    roles: frozenset[str]                      # model roles used: {"generator", "embedder", "judge", ...}
    dataset: DatasetSource[S]
    default_sample: int
    sample_seed: int
    stratify: bool
    variants: Sequence[Variant[S, O, R]]
    score: Callable[[S, O], Scores]            # PURE
    metrics: Sequence[MetricSpec]              # order = chip order
    build_lesson: Callable[["LessonResults"], Lesson]   # PURE
    claims: Sequence[Claim] = ()
    prepare: Callable[["PrepareContext", Sequence[S]], Awaitable[R]] | None = None
    prepare_version: str = "1"                 # artifacts cache key component
```

### 4.2 What a variant sees (`L/orchestration/context.py`)

```python
class RunContext:
    llm: ChatGateway                         # metered: each call becomes a CallRecord on the current sample
    def chat_model(self, role: str = "generator", **model_kwargs) -> BaseChatModel: ...  # GatewayChatModel
    def model(self, role: str) -> str: ...   # role -> alias (never hard-code aliases)
    embedder: Embedder
    reranker: Reranker | None
    tools: ToolMeter                         # tools.record(name) or ToolMeteringCallback for LangChain
    span: SpanHandle                         # nested spans for non-LLM steps (retrieval, validation)
    today: date                              # frozen per run config, never date.today() in a variant
    seed: int

class PrepareContext:                        # for one-off setup: indexing a corpus, embedding tool catalogs
    embedder: Embedder; vector_store: Callable[[str, int], VectorStore]; keyword_index: Callable[[], KeywordIndex]
    artifacts: ArtifactCache                 # keyed by (lesson, prepare_version, dataset revision)
    llm: ChatGateway                         # metered under role "prepare"; counted in budget, not in metrics
```

### 4.3 Ports (`L/ports.py`)

```python
@dataclass(frozen=True)
class ChatRequest:
    role: str; alias: str
    messages: tuple[Message, ...]
    tools: tuple[ToolSpec, ...] = ()
    tool_choice: str | None = None
    response_format: JSON | None = None      # {"type": "json_object"} | {"type": "json_schema", ...}
    temperature: float = 0.0
    seed: int | None = None
    max_tokens: int | None = None
    extra: Mapping[str, JSON] = {}           # provider passthrough (e.g. parallel_tool_calls)

@dataclass(frozen=True)
class ChatResult:
    content: str | None
    tool_calls: tuple[ToolCall, ...]         # raw argument strings preserved (parse failures are data)
    finish_reason: str | None
    usage: Usage                             # prompt, completion, cached_prompt, reasoning tokens
    ttft_ms: float | None                    # first content OR tool-call-argument delta
    latency_ms: float
    upstream_model: str                      # resolved model id
    system_fingerprint: str | None

class ChatGateway(Protocol):
    async def complete(self, req: ChatRequest) -> ChatResult: ...

class Embedder(Protocol):
    async def embed(self, texts: Sequence[str], *, role: str = "embedder") -> EmbedResult: ...
class Reranker(Protocol):
    async def rerank(self, query: str, docs: Sequence[str], top_n: int) -> RerankResult: ...
class VectorStore(Protocol):
    async def upsert(self, items: Sequence[VectorItem]) -> None: ...
    async def search(self, vector: Sequence[float], k: int, where: Mapping[str, JSON] | None = None) -> list[Hit]: ...
class KeywordIndex(Protocol):
    def add(self, docs: Sequence[KeywordDoc]) -> None: ...
    def search(self, query: str, k: int) -> list[Hit]: ...
class Tracer(Protocol):
    def sample_span(self, *, lesson: str, variant: str, run_id: str, sample_id: str, trace_seed: str) -> ContextManager[SpanHandle]: ...
    def flush(self) -> None: ...
class ResultStore(Protocol):
    def cached_sample_ids(self, key: RunKey) -> set[str]: ...
    def append(self, key: RunKey, records: Sequence[SampleRecord]) -> None: ...
    def load(self, key: RunKey) -> tuple[RunManifest, list[SampleRecord]] | None: ...
    def write_manifest(self, key: RunKey, manifest: RunManifest) -> None: ...
```

### 4.4 Results handed to `build_lesson` (`L/domain/types.py`)

```python
class Usage(BaseModel):         prompt_tokens: int; completion_tokens: int; cached_prompt_tokens: int = 0; reasoning_tokens: int = 0
class CallRecord(BaseModel):    kind: Literal["chat", "embed", "rerank"]; role: str; alias: str; upstream_model: str
                                usage: Usage; ttft_ms: float | None; latency_ms: float; offset_ms: float
                                finish_reason: str | None; transport_attempts: int; request_hash: str
class SampleRecord(BaseModel):  sample_id: str; stratum: str; status: Literal["ok", "transport_error", "crash"]
                                output: JSON | None; scores: dict[str, float | bool | None]
                                calls: list[CallRecord]; tool_calls: int; wall_ms: float; excluded_ms: float
                                error: str | None; trace_id: str | None
class VariantResult(BaseModel): variant_id: str; sample_size: int; metrics: dict[str, float | None]
                                diagnostics: dict[str, JSON]   # CIs, error/timeout rates, cache-hit share, judge cost
                                trace_url: str | None; manifest: RunManifest; records: list[SampleRecord]
class MeasuredStep(BaseModel):  metrics: dict[str, float | None]; measurement: Measurement; trace_url: str | None
class LessonResults(BaseModel): lesson_id: str; variants: dict[str, VariantResult]; provenance: Provenance
```

`build_lesson(results)` rules (enforced at export, §6.4):
- `lesson.provenance` must be `results.provenance` unchanged (build it with `provenance=results.provenance`).
- A step with `measurement.variant = v` must have every non-null metric equal to `results.variants[v].metrics[id]`. Use `lab.authoring.measured_step(results, v)` and spread its fields into the step.
- A step without measurement has all-null metrics (already rule L22/L4 in the contract).
- Numbers in prose, badges and payload previews are interpolated from `results` (`lab.authoring.fmt_metric`, `example`), never typed by hand. Qualitative statements in prose ("drops", "recovers") are backed by a `Claim`.

---

## 5. Measurement Methodology (normative)

### 5.1 Timing
- **Clock:** `time.perf_counter_ns()` inside the gateway adapter; never wall-clock time.
- **Streaming always.** Every chat call streams with `stream_options={"include_usage": true}`.
- **TTFT** (per call) = request send → first chunk carrying non-empty `content` **or** tool-call `arguments`/`name` (role-only and empty chunks ignored). Some providers buffer tool calls; then TTFT ≈ latency, which is reported honestly and noted by `lab doctor`'s capability probe.
- **Call latency** = request send → stream end.
- **Request latency (`wall_ms`)** = wall time of `variant.run(sample)` measured after the concurrency slot and rate-limit token are acquired, **minus** `excluded_ms` (time in failed transport attempts and backoff sleeps). Semantic retries (e.g. validate-and-retry) are part of the technique and are included.
- **Request-level TTFT** aggregators offer `which="first"` (first call of the request) and `which="final"` (first token of the last generator call, i.e. what a user waits for). The lesson picks one and says so in the `MetricDef.description`.
- **Percentiles:** linear interpolation (type 7) over `ok` samples. `p95` with fewer than 20 samples is flagged by `lab report`.
- **Warmup:** `warmup_calls` (default 2) unmeasured minimal calls per alias before measuring, to avoid cold-start skew.

### 5.2 Tokens and cost
- Tokens come **only** from the provider `usage` (final stream chunk): `prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`, `completion_tokens_details.reasoning_tokens`. Missing usage on a live call is a transport-level error for that call (retried, then the sample is `transport_error`). `tiktoken` is used **only** for pre-run estimates.
- **Pricing** lives in `lab/config/pricing.toml`, versioned in git and keyed by upstream model id (not alias, since aliases can be remapped):
  ```toml
  version = "2026-11-30"
  source = "https://opencode.ai/docs/zen"   # "Pricing" and "Embedding pricing" tables, captured 2026-11-30

  [models."deepseek-v4.1-flash"]            # chat-small, chat-resilient, demo-broken-primary
  input_per_mtok = 0.12                     # temporary 60% discount
  cached_input_per_mtok = 0.0024
  output_per_mtok = 0.48
  list_input_per_mtok = 0.30                # undiscounted; informational (`lab estimate --list-prices`)
  list_cached_input_per_mtok = 0.006
  list_output_per_mtok = 1.20

  [models."muse-wonder-1.0"]                # chat-small-backup
  input_per_mtok = 4.00
  cached_input_per_mtok = 0.20
  output_per_mtok = 20.00

  [models."kimi-k3.1-pro"]                  # chat-large
  input_per_mtok = 2.00
  cached_input_per_mtok = 0.20
  output_per_mtok = 10.00

  [models."gpt-6-luna"]                     # judge, chat-large-backup (prices for prompts <= 272K tokens)
  input_per_mtok = 0.10
  cached_input_per_mtok = 0.01
  output_per_mtok = 0.50

  [models."bge-m3"]                         # embed
  input_per_mtok = 0.01

  [models."BAAI/bge-reranker-base"]         # rerank, self-hosted TEI: no per-call price
  input_per_mtok = 0.0
  ```
  `call_cost = (prompt − cached)·input + cached·cached_input + completion·output` per 1M tokens. Reasoning tokens are billed as output (already in `completion_tokens`). Embedding/rerank use `input_per_mtok`. Metrics, ledger and estimates use the current billed price; `lab doctor` warns when `version` is older than 30 days (discounts expire). The numbers must equal the `model_info` prices in `infra/litellm/config.yaml`; when a discount ends, both files change in one commit and `version` is bumped.
- **`cost_per_1k_usd`** = mean request cost over `ok` samples × 1000, counting roles in `MetricSpec` (default: all roles except `judge` and `prepare`). Judge cost is measurement overhead: reported in `diagnostics.judge_cost_usd` and counted in the budget.
- Provider prompt caching is real behaviour and is kept in cost; `diagnostics.cached_prompt_share` makes it visible. The pricing table version goes into `provenance.notes`.
- The gateway's `x-litellm-response-cost` (when present) is stored as a cross-check; `lab report` warns if it deviates from the table by more than 10%.

### 5.3 Standard aggregators (`L/domain/aggregate.py`)
`tokens_per_request(roles)`, `latency_p(q)`, `ttft_p(q, which)`, `cost_per_1k(roles)`, `rate(score_key)` (fraction of samples where the score is `True`; `None` scores excluded), `mean_score(score_key)`, `llm_calls_per_request(roles=("generator",))`, `tool_calls_per_task()`, `recall_at_k(score_key)` / `mrr(score_key)` as means of per-sample scores computed in the lesson's pure `score`. Denominator is always `ok` samples; the count is `VariantResult.sample_size` and `Measurement.sample_size`.

### 5.4 Determinism
- `temperature=0` by default; `seed=run_config.seed` sent when the alias declares `supports_seed = true` in `models.toml`. `system_fingerprint` and `upstream_model` are recorded per call.
- Prompts must be pure functions of (sample, variant params, `ctx.today`). `ctx.today` is frozen in the run config so validators like "date is in the future" replay identically.
- LLM outputs remain non-deterministic across runs; reproducibility comes from the cache: **export reads cached records, so the same cache always yields byte-identical lesson JSON.**
- Sampling: seeded permutation prefix (§2 `sampling.py`), stratified round-robin when `stratify=True`.

### 5.5 Concurrency, rate limiting, retries, timeouts
- `asyncio` with a global `Semaphore(concurrency)` (default 4) and a per-alias token bucket (`rpm` in `models.toml`). Concurrency is recorded in the run config (it affects latency).
- Transport retries: 429, 5xx, connect/read errors, timeouts; exponential backoff with seeded jitter, `max_attempts` default 4; `Retry-After` honoured. Exhausted → sample `transport_error` (excluded from metrics, counted in `diagnostics.transport_error_rate`).
- Per-call timeout default 60 s (`lab.toml`). Timeouts are transport errors, not latency observations; `lab report` shows the timeout rate so they cannot silently hide a slow tail.
- Health thresholds (`lab.toml`): run aborts if `transport_error_rate > 0.05` after at least 20 samples; export refuses any variant with crashes or above-threshold transport errors (overridable with explicit flags, recorded in `provenance.notes`).

### 5.6 Scheduling across variants
When several variants run in one `lab run`, work items are interleaved (`scheduling.interleave`) so every variant samples the same provider-load window; latency comparisons between steps are not confounded by time-of-day drift. `--sequential` disables it.

### 5.7 Sample sizes and uncertainty
- **One pass per sample** (no repeated runs per sample, decided); uncertainty comes from confidence intervals.
- Lessons declare `default_sample`, sized so `lab estimate` fits the lesson's share of the budget (default US$ 0.50 per lesson). Small samples are acceptable; there is no fixed minimum, but the lesson must state `n` and must not claim differences the CIs do not support. For scale: at n = 100 a 95% CI on a rate is about ±10 pp; at n = 50, about ±14 pp. `lab report` prints Wilson intervals for rates and bootstrap CIs (seeded) for latency percentiles and means, and flags adjacent steps whose difference is within overlapping CIs. CIs stay in `diagnostics`; the contract has no field for them. Claims (§4.1) should be written against effects larger than the CI.
- `--sample N` overrides; growing N reuses cached samples (prefix property).

### 5.8 Budget guard (mandatory)
Two USD caps apply to every paid call, plus a token cap:
- **Per run:** `max_usd`, default **0.50** (`LAB_MAX_USD`, `lab.toml`, `--max-usd`).
- **Total:** `total_max_usd`, default **5.00** (`LAB_TOTAL_MAX_USD`, `lab.toml`), checked against `ledger_total(lab/spend.jsonl)`. `--max-usd` can never raise it; raising the total is a reviewed edit to `lab.toml` (a user decision).
- **Tokens:** `max_tokens` per run (applies even if a model is zero-priced).

1. **Pre-run estimate** (`lab estimate`, and automatically before `lab run`): per variant × remaining samples, `prompt_tokens ≈ tiktoken(o200k_base)` of the rendered sample text + tool schemas when the variant provides an optional `estimate(sample) -> CallEstimate`, otherwise a sample-text heuristic; `× expected_calls`; completion bounded by `max_tokens`; `× safety_factor` (default 1.5); plus warmup, `prepare` and judge estimates; priced at current billed prices (`--list-prices` also shows the undiscounted figure). Refused (exit 2, before any call) if `budget_decision` aborts on either USD cap or the token cap. The output shows the estimate, the per-run cap, the ledger total and what is left of the total.
2. **Live projection:** after `probe_samples` (default 5) per variant, projected total = actual spend + mean observed cost × remaining. Abort if the projection breaks either cap.
3. **Hard stop:** `MeteredGateway` checks `budget_decision` before every call and refuses new calls once either cap would be crossed; in-flight calls finish, their cost is ledgered, completed samples are already cached, the manifest is marked `aborted`, and `lab run` can resume (with a higher `--max-usd` if the per-run cap was the reason, within the total).
4. **Everything paid is ledgered:** measured calls, warmup, `lab doctor` capability probes (doctor shows their estimated cost first and needs `--probe` to spend), `prepare` and judge calls. Replay and fake modes spend nothing and write nothing to the ledger.
5. **Backstop outside the repo:** the OpenCode Console account budget/credit limit (user action) should be set at or near US$ 5, so a lab bug cannot overspend.

`lab budget` (and `make lab-budget`) prints ledger totals per lesson and kind, and the remaining total.

---

## 6. Runs, Cache, Export

### 6.1 Run config and cache keys
`RunConfig` = `{lesson_id, variant_id, variant_version, variant_params, roles→aliases, aliases→upstream models (from /model/info), dataset revision, sample_seed, stratify, temperature, seed, max_tokens, today, concurrency, prepare_version, framework_measurement_version}`. `config_hash = sha256(canonical(RunConfig))[:16]`. Sample count is **not** in the hash (prefix property). The manifest also stores `variant_source_digest` (sha256 of the variant's module source) to warn about edits without a `version` bump.

### 6.2 Cache layout (`lab/.cache/`, gitignored)
```text
datasets/<source>/<revision>/<files> + meta.json   # license, gated flag, sha256, fetched_at
runs/<lesson>/<variant>/<config_hash>/manifest.json # RunManifest: config, mode (live|replay|fake), git commit, dirty,
                                                    # started_at, finished_at, status (complete|aborted), pricing_version
runs/<lesson>/<variant>/<config_hash>/samples.jsonl # one SampleRecord per line, append-only
artifacts/<lesson>/<prepare_version>-<revision>/    # prepare outputs (e.g. embedded tool catalog)
```

### 6.3 Modes
| Mode | Gateway | Used by | Provenance |
|---|---|---|---|
| `live` (default) | `LiteLLMGateway` (+ optional `RecordingGateway` with `--record-cassettes`) | real measurement | eligible for `placeholder=false` |
| `replay` (`--offline`) | `ReplayGateway`, cassette miss = error | lesson tests, CI, dev without key | `placeholder=true` |
| `fake` (`--fake`) | `FakeGateway` | framework tests, site preview before the key exists | `placeholder=true` |
| `--dry-run` | none | plan only: resolve config, select sample, estimate, show cache hits | nothing written |

Replay timings are the recorded ones; replayed runs still export as placeholders because the cassette subset is small and not the measured sample. Committed cassettes are capped at **5 samples per variant** (decided); `--record-cassettes` records only the first 5 samples of the selected prefix.

### 6.4 Export checks (`LabIssue` codes)
| Code | Rule |
|---|---|
| E1 `run_missing` | Every variant referenced by a step has a `complete` run for its **current** config hash. |
| E2 `run_stale` | Variant source digest changed since the run without a `version` bump (warning; `--allow-stale` to proceed, recorded in notes). |
| E3 `mixed_commits` | All variant runs share one `lab_commit` (`--allow-mixed-commits` to proceed, listed in notes). |
| E4 `dirty_run` | A live run was produced from a dirty `lab/` or `contract/` tree (blocks `placeholder=false`). |
| E5 `run_unhealthy` | Crashes > 0, or transport error rate above threshold. |
| E6 `claim_failed` | A `Claim` does not hold for the results (narrative must be revised). |
| E7 `number_not_measured` | A step metric differs from the measured value for its variant. |
| E8 `provenance_altered` | `lesson.provenance != results.provenance`. |
| E9 `contract_invalid` | `build_lesson` raised (contract model validator) or the written file fails the contract check. |
| E10 `pricing_missing` | A resolved upstream model has no price. |
| E11 `model_mismatch` | A call was served by an upstream model other than the alias's resolved model (e.g. a gateway fallback). The infra plan forbids fallbacks on lesson aliases; the lab still verifies it per call. Not blocking for a variant with `"fallback"` in `gateway_features`: the served model and fallback count are recorded per call and become measurable data. |
| E12 `gateway_cache_hit` | A measured call was answered from the LiteLLM cache (cache is opt-in per request; detected from the response headers). Only a variant with `"cache"` in `gateway_features` may opt in, and for it a hit is data, not an error. |

Export writes `lessons/<id>.json` = `canonical_json(lesson)` only when there are no blocking issues; `--check-only` runs everything without writing.

### 6.5 Provenance mapping
| Contract field | Source |
|---|---|
| `placeholder` | `true` unless every manifest is `mode=live`, clean tree, complete. |
| `run_date` | Latest `finished_at` (date) across the variant runs. |
| `lab_commit` | Shared `git rev-parse HEAD` recorded at run start (full 40-hex). |
| `models` | One `ModelRef` per (role, upstream model) used, sorted by role. `name` = upstream model id resolved via the gateway (aliases are infra-internal). |
| `datasets` | From `DatasetInfo`: `name`, `url`, `license`, `subset`, `revision` (`DatasetRef.revision`, implemented in the contract), `sample_size` = max sample size across variants. |
| `notes` | Pricing table version, sampling description (n per variant, stratification), any override flags used. |
| `Step.trace_url` | `traces.trace_url(LANGFUSE_PUBLIC_URL, LANGFUSE_INIT_PROJECT_ID, representative trace id)`; `null` when the public URL is unset or not `https://`. The lab runs on the laptop against local infra (decided), so every published lesson has `trace_url: null` until a public VPS Langfuse exists; the site hides the link. |

### 6.6 Langfuse
- One trace per (variant run, sample): name `<lesson>/<variant>`, tags `lesson:<id>`, `variant:<id>`, `run:<config_hash>`, `mode:<mode>`; `session_id = <lesson>:<variant>:<config_hash>` groups a run; metadata = sample id, stratum, scores.
- Trace id is deterministic: `Langfuse.create_trace_id(seed=f"{config_hash}:{sample_id}")` (SDK v5 API name to confirm in todo spike S3), stored in `SampleRecord.trace_id`.
- **Generations come from the gateway by default.** The infra plan enables LiteLLM's Langfuse callback and correlates it with a W3C `traceparent` header. The lab therefore sends `traceparent` (trace id + current span id) on every gateway request, so LiteLLM's generation (model, usage, cost, completion start time) nests under the lab's sample trace, and the lab emits **spans only** (sample, retrieval, validation, tool execution). Config `tracing.generations = "gateway" | "lab"`: with `"lab"` (gateway callback off), the lab emits the generation itself with `usage_details`, `cost_details` from the pricing table and `completion_start_time` from its TTFT. Never both, so there are no duplicate generations.
- Scores (`parsed`, `correct`, …) are attached as Langfuse scores on the trace.
- SDK exports in the background; `flush()` at end of run. Tracing failures never fail a run (logged, `diagnostics.trace_errors`). Without keys, or with `--no-trace`, `NoopTracer` is used and `trace_id` is `null`.

### 6.7 Datasets
- Public datasets only. `lab datasets fetch` refuses sources whose metadata says gated/private, verifies the declared SPDX license against source metadata (mismatch = error unless the lesson sets an explicit, reviewed override with reason), pins `revision`, and stores sha256 per file in `lab/datasets.lock.toml` (committed). Subsequent loads verify checksums.
- Tiny fixture subsets for tests are committed only when `redistributable=True`, with an `ATTRIBUTION.md` (name, URL, license, revision).

### 6.8 Catalog publish
`lab publish <id>` sets `status: ready`; `lab unpublish <id>` sets `coming_soon`. Preconditions: `lessons/<id>.json` exists, validates, `placeholder == false`. The catalog is written canonically and the contract check (C1–C4, X3, X4) must pass, otherwise the previous bytes are restored and the command exits 1.

---

## 7. CLI (`uv run --project lab lab …`)

| Command | Behaviour |
|---|---|
| `lab list` | Registered lessons: catalog status, variants, default sample, cached sample counts per variant for current hashes, export freshness. |
| `lab doctor [--probe]` | Environment checks (§2 `doctor.py`); works with no key (reports `skipped`). Paid capability probes run only with `--probe` (cost shown first, ledgered). |
| `lab budget` | Spend ledger totals per lesson and kind, per-run cap, total cap, remaining. No network. |
| `lab datasets fetch\|verify\|lock <lesson_id>` | Dataset download/verification/pinning. |
| `lab estimate <lesson_id> [--sample N] [--variants a,b] [--list-prices]` | Pre-run cost/token estimate per variant and total vs limits. |
| `lab run <lesson_id> [--sample N] [--variants a,b] [--concurrency C] [--max-usd X] [--force] [--sequential] [--no-trace] [--record-cassettes] [--offline \| --fake] [--dry-run]` | Run (resumable; cached samples skipped unless `--force`). Exit 2 on budget abort, 3 on health abort. |
| `lab report <lesson_id>` | Per-variant metrics with CIs, error/timeout rates, cache-hit share, judge overhead, LiteLLM cost cross-check, warnings. From cache only. |
| `lab export <lesson_id> [--check-only] [--allow-stale] [--allow-mixed-commits]` | Build and write `lessons/<id>.json` from cache (no network). |
| `lab publish\|unpublish <lesson_id>` | Flip catalog status with contract validation. |
| `lab cache ls\|prune [--lesson ID] [--keep-current]` | Inspect/prune runs not matching current hashes. |

`Makefile` (same conventions as the existing `contract-*` targets: `.PHONY`, `## help` text, a `LAB := uv run --project lab` variable):
- `lab-test: $(LAB) pytest -q -p no:cacheprovider lab/tests` (explicit path: run from the repo root without it, pytest would also collect `contract/tests` and `infra/tests`; sockets disabled by default via `pytest-socket`).
- `lab-check: cd lab && uv run ruff check . && uv run ruff format --check . && uv run mypy`, then `$(MAKE) lab-test`.
- `lab-budget: $(LAB) lab budget`.

---

## 8. Configuration

- **Env (root `.env`, documented in the root `.env.example`; the combined list is `.planning/infra/spec.md` §3.3)**, reusing the infra plan's names: `LITELLM_BASE_URL`, `LITELLM_MASTER_KEY` (no LiteLLM DB, so no virtual keys; the master key also reads `/model/info`), `LANGFUSE_BASE_URL` (the name the Langfuse Python SDK v5 reads; infra keeps `LANGFUSE_HOST` equal to it), `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_INIT_PROJECT_ID`, `LANGFUSE_PUBLIC_URL` (non-https = no `trace_url`), `PGVECTOR_URL`, `TEI_RERANK_URL` (fallback rerank path), `HF_TOKEN` (optional). Lab-only: `LAB_MAX_USD` (default 0.50), `LAB_TOTAL_MAX_USD` (default 5.00), `LAB_MAX_TOKENS`. `OPENCODE_API_KEY` is used by LiteLLM only; the lab never reads it. `settings.py` refuses `LAB_MAX_USD > LAB_TOTAL_MAX_USD`.
- **`lab/config/models.toml`** (the alias → upstream table must equal `.planning/decisions.md` and `infra/litellm/config.yaml`; `lab doctor` fails on a mismatch with `/model/info`):
  ```toml
  [roles]                         # default role -> LiteLLM alias
  generator = "chat-small"
  generator_alt = "chat-small-backup"   # second model for comparisons
  generator_large = "chat-large"        # only agents, supervisor, capstone
  judge = "judge"
  embedder = "embed"
  reranker = "rerank"

  [aliases.chat-small]
  expected_upstream = "deepseek-v4.1-flash"
  supports_seed = true                  # capability flags start optimistic; `lab doctor --probe` corrects them
  supports_json_schema_strict = true
  rpm = 60
  [aliases.chat-small-backup]
  expected_upstream = "muse-wonder-1.0"
  [aliases.chat-large]
  expected_upstream = "kimi-k3.1-pro"
  [aliases.chat-large-backup]
  expected_upstream = "gpt-6-luna"
  [aliases.judge]
  expected_upstream = "gpt-6-luna"
  [aliases.embed]
  expected_upstream = "bge-m3"
  dimensions = 1024
  [aliases.rerank]
  expected_upstream = "BAAI/bge-reranker-base"

  [lessons.structured-outputs-tool-calling.roles]   # optional per-lesson overrides
  generator = "chat-small"
  ```
  If `kimi-k3.1-pro` fails, a lesson remaps `generator_large = "chat-large-backup"` here (the manual fallback in `.planning/decisions.md`); provenance records the model that actually served.
- **`lab/config/lab.toml`**: `concurrency=4`, `timeout_s=60` (equals the gateway `router_settings.timeout`), `max_attempts=4`, `warmup_calls=2`, `probe_samples=5`, `safety_factor=1.5`, `max_usd=0.50`, `total_max_usd=5.00`, `max_tokens=5_000_000`, `transport_error_abort=0.05`, `rerank_provider="gateway" | "tei" | "none"`, `tracing.generations="gateway" | "lab"`.
- Lesson 8 aliases (`chat-resilient`, `demo-broken-primary`) are used only by the lesson 8 module. A variant that demonstrates gateway behaviour declares it in `Variant.gateway_features` (`"fallback"`, `"cache"`); only then are E11/E12 downgraded from blocking to recorded diagnostics for that variant, and only the declared feature (§4.1, §6.4). Free OpenCode models do not work through third-party clients, so every model is paid; the USD guard is always meaningful.
- `pricing.toml` stays the source of truth for lesson cost (versioned, sourced). `lab doctor` cross-checks it against the `input_cost_per_token`/`output_cost_per_token` that LiteLLM's `/model/info` reports and warns on drift.
- Lesson code only references **roles**; aliases live in config; upstream models are resolved from the gateway and normalised with `domain.models.upstream_id`.

---

## 9. Worked Example: Lesson 1 `structured-outputs-tool-calling` mapping

Pattern only; the lesson planner owns prompts, scoring details, scenes and prose.

**Dataset (verified 2026-11-30 via the Hugging Face API):** `gorilla-llm/Berkeley-Function-Calling-Leaderboard`, license **Apache-2.0** (card metadata), **not gated**, pin revision `61fc0608cfd831fcfbbaa676ebdfef0ed963eeda`. Files: `BFCL_v3_simple.json` (400 records: one function, one expected call) and `BFCL_v3_multiple.json` (200 records: 2–4 candidate functions, one expected call), ground truth in `possible_answer/<same file>`. Files are JSON Lines despite the `.json` extension. `redistributable=True` (Apache-2.0, with attribution).
- Record: `{"id", "question": [[{"role","content"}]], "function": [{"name","description","parameters"}]}`; answer: `{"id", "ground_truth": [{"<fn>": {"<param>": [acceptable values…]}}]}` where `""` in the list means "optional, may be omitted".
- Quirks the dataset loader must normalise (pure functions in `dataset.py`): parameter types use BFCL names (`"dict"`, `"float"`, `"tuple"`, `"any"`) → JSON Schema (`object`, `number`, `array`, unconstrained); function names contain dots (`math.factorial`), invalid for OpenAI tool names (`^[a-zA-Z0-9_-]{1,64}$`) → reversible mangling (`math.factorial` ↔ `math_factorial`, collision-checked).

**Module:** `lab/src/lab/lessons/structured_outputs_tool_calling/`
- `dataset.py`: `BfclSample(id, stratum: "simple" | "multiple", question, functions, ground_truth)`; `SOURCE = HfJsonlSource(info=DatasetInfo(name="Berkeley Function Calling Leaderboard (BFCL) v3", url="https://huggingface.co/datasets/gorilla-llm/Berkeley-Function-Calling-Leaderboard", license="Apache-2.0", revision="61fc060…", subset="simple + multiple (sampled)", redistributable=True), files=[…])`.
- `LESSON`: `roles={"generator", "embedder"}`, `default_sample=100` (sized to the US$ 0.50 cap, see budget sanity below; the lesson 1 plan may change it after `lab estimate`), `stratify=True` (50 simple + 50 multiple), `sample_seed` fixed.
- `prepare`: build the deterministic distractor pool (all BFCL `simple`+`multiple` functions not in the sample's own set, seeded) and embed every tool description once into `InMemoryVectorStore` (artifact-cached; role `prepare`/`embedder`, counted in budget, not in step metrics).

| Step (fixture) | Variant id | Technique (framework calls) | Notes for the lesson planner |
|---|---|---|---|
| `prompt-and-pray` | `prompt_only` | `ctx.llm.complete` with function docs in the system prompt, "reply only with JSON `{name, arguments}`", `json.loads` | Output keeps raw text so parse failures are data. |
| `json-mode` | `json_mode` | same + `response_format={"type": "json_object"}` | |
| `strict-schema` | `strict_schema` | `response_format` = strict JSON Schema derived from the sample's function(s) (union over candidates for `multiple`) | Strict mode requires all properties required + `additionalProperties: false`; optional params become nullable. Needs `supports_json_schema_strict` (doctor probe). |
| `validate-and-retry` | `validate_retry` | strict schema + Pydantic model generated from the function params (types, enums, required) + **one** retry with the validation error | BFCL has no dates; the "date in the past" story in the example needs a BFCL-appropriate rule (types/enums/ranges). |
| `native-tool-calling` | `native_tools_5` | `tools=` sample functions padded to 5 with distractors, `tool_choice="auto"`, stub executor returns a canned result, second call for the final answer | BFCL `simple`/`multiple` are not executable; tool results are stubs, so `llm_calls_per_request` reflects the loop, correctness is judged on the first tool call. |
| `tool-sprawl` | `native_tools_48` | padded to 48 tools | Matches the example's provenance note. |
| `tool-shortlist` | `tool_shortlist_6` | embed question (`ctx.embedder`), top-6 from the prepared index, bind those | Diagnostic score `shortlist_hit` (expected function in top 6). |
| `recap` | reuses `tool_shortlist_6` | | |

- `scoring.py` (pure): `score(sample, output) -> {"parsed": bool, "correct": bool, "shortlist_hit": bool | None}`; `correct` = subset of the BFCL AST checker (function name match after un-mangling; every required param present; each value in the acceptable list with BFCL's type coercions; optional params either absent or acceptable). Unit-tested against real BFCL ground-truth rows.
- `metrics.py`: `parse_failure_rate = rate(parsed=False)`, `success_rate = rate("correct")`, `latency_p50_ms = latency_p(50)`, `tokens_per_request(roles=("generator",))`, `cost_per_1k_usd = cost_per_1k(("generator","embedder"))`, `llm_calls_per_request(("generator",))`, using `metric_defs` factories with the example's labels/descriptions.
- `narrative.py`: `build_lesson(results)` writes steps with `**measured_step(results, "json_mode")`; prose like `f"Parse failures drop from {fmt_metric(results, 'prompt_only', 'parse_failure_rate')} …"`; payload previews from `example(results, "json_mode", where=lambda r: not r.scores["correct"])`. `CLAIMS` include "JSON mode lowers parse failures vs prompt-only", "strict schema has 0 parse failures", "48 tools cost more per 1k than 5 tools", "shortlist recovers success rate vs 48 tools".
- **Budget sanity:** per sample ≈ (0.6 + 0.65 + 0.8 + 0.9 + 1.5 + 4.9 + 1.6) k ≈ 11 k tokens across the 7 variants, ~90% input. At n = 100 that is ≈ 1.0 M input + 0.1 M output on `deepseek-v4.1-flash` = 1.0 × $0.12 + 0.1 × $0.48 ≈ **$0.17** actual, ≈ $0.26 estimated with the 1.5 safety factor, inside the US$ 0.50 per-lesson cap. (At list prices, $0.30 / $1.20, the same run would cost ≈ $0.42.) n = 200 would exceed the cap once the safety factor is applied.
- **Narrative:** scenes and payloads use real BFCL questions (decided); no flight-search analogy. The fixture's flight story is site-development placeholder text only.

---

## 10. Contract Change Requests

All five were accepted and are implemented in `contract/` (contract spec §11 change log). The lab uses these exact names (verified against `contract/src/lesson_contract/` on 2026-11-30):

| CR | Change | Status | Lab usage |
|---|---|---|---|
| CR1 | `DatasetRef.revision: str \| None` | implemented | `provenance.datasets[].revision` from `DatasetInfo.revision`. |
| CR2 | `format_value(value, metric) -> str`, exported from `lesson_contract` and `lesson_contract.authoring`; golden set `contract/fixtures/format-vectors.json` | implemented; rounding rule being switched to decimal-representation half-up (`.planning/decisions.md`) | `lab.authoring.fmt_metric` delegates to it; the lab never formats numbers itself, so the rounding switch needs no lab change. |
| CR3 | `run_check(lessons_dir, schema_dir: Path \| None, today)` and `validate_repository(lessons_dir, today=None)` | implemented | `contract_io` calls `validate_repository(Path("lessons"))`. |
| CR4 | `canonical_json(Catalog)` | implemented and tested | `publish` writes `canonical_json(catalog)`. |
| CR5 | `ModelRef.name` = upstream model id | documented in the model and schema | `upstream_id()` output. |

No open contract requests from the lab.

---

## 11. Files Impacted

**Files to modify (implementation phase, not now):**
- `.env.example`: the "Lab" section (`LAB_MAX_USD`, `LAB_TOTAL_MAX_USD`, `LAB_MAX_TOKENS`) as listed in `.planning/infra/spec.md` §3.3. If infra has not rewritten the file yet, append only this section; never remove infra's variables.
- `Makefile` (exists): add `lab-test`, `lab-check`, `lab-budget`; do not touch `contract-*` or `infra-*` targets.
- `README.md`: one paragraph on the lab and `make lab-check`.
- `lessons/catalog.json`: only via `lab publish`.

**Files to create:** everything under `lab/` listed in §3, plus `.github/workflows/lab.yml` and `docs/architecture/lab/lab-framework.md` (promoted from `.planning/lab/architecture.md`).

---

## 12. Testing & Verification Strategy

- **Unit (Layer 1), business language:** percentiles (n=1, ties, p95 boundary), Wilson/bootstrap determinism; cost incl. cached and reasoning tokens and missing price; recall@k/MRR (no relevant docs, k > len); aggregators exclude transport errors and `None` scores; sampling prefix property (`select_sample(n=50)` is a prefix of `n=200`) and stratification balance; config hash ignores sample count and changes with `version`/params/aliases/upstream; budget estimate/projection/decision (per-run cap, total cap against a ledger already at $4.80, token cap; the reason names the cap that tripped); `upstream_id` prefix stripping; interleave is a seeded permutation covering every pair once; provenance placeholder rule and commit/date selection; every export issue code E1–E12; claims; representative sample; trace URL only for https base; `set_status`.
- **Adapters (offline):** `LiteLLMGateway` against `respx`-mocked SSE streams (content stream, tool-call stream, usage in final chunk, missing usage, 429 then success) asserting TTFT/usage parsing with an injected clock; cassette record → replay round-trip and miss error; `FsResultStore` append/resume/partial line recovery; `NoopTracer` when keys absent; HF fetcher against a local fixture directory (gated → refuse, license mismatch → error, checksum mismatch → error). `PgVectorStore` integration test marked `pg`, skipped unless `PGVECTOR_URL` is reachable (not in CI).
- **Integration (Layer 2) with `FakeGateway` and a tmp repo tree** (`tests/toy_lesson`, 3 steps, 2 variants): run → cache → export → file validates with `lesson_contract` and is canonical; rerun = zero calls; `--sample` growth runs only new samples; budget pre-abort and mid-run hard stop then resume; every fake paid call (warmup, prepare, judge, measured) lands in the ledger and replay/fake modes write nothing; the ledger survives `lab cache prune` and does not make the tree dirty; transport retries excluded from latency; crash blocks export; tampered step metric → E7; fake mode → `placeholder=true`; publish refuses placeholder and restores catalog on failed check.
- **Per-lesson (template for lesson planners):** `build_lesson(recorded results fixture)` validates; claims hold on the fixture; `lab run <id> --offline --sample 5` replays cassettes; scoring unit tests on real dataset rows; registry ids ⊆ `lessons/catalog.json` ids.
- **Repository:** every file in `lessons/` passes `make contract-check` (existing gate).
- **CI:** `.github/workflows/lab.yml` runs `make lab-check` with sockets disabled; no secrets.
- **Live smoke (manual, after the key exists):** `lab doctor --probe`, then `lab run structured-outputs-tool-calling --sample 10`, check traces in Langfuse, `lab report`, `lab budget`.
- **Realistic seed data:** BFCL rows (committed tiny subset under `lab/tests/fixtures/datasets/structured-outputs-tool-calling/` with attribution), SSE fixtures captured from a real LiteLLM stream once available (synthetic but OpenAI-spec-shaped before that), recorded `SampleRecord` JSONL for the toy lesson.

## 13. Decisions Taken (revisit candidates)

1. One metered `ChatGateway` port over the `openai` client (streaming) is the only path to an LLM; LangChain/LangGraph/Ragas use it through `GatewayChatModel`, so every call is timed, costed, traced, cached and replayable the same way.
2. Replay at the gateway port (recorded `ChatResult` incl. timings), not at the HTTP layer, so replayed timings are meaningful and LangChain is covered.
3. Results cache is the measurement of record; export never calls the network.
4. Cache key excludes sample count; sample selection is a seeded prefix.
5. Pricing keyed by upstream model id, versioned in git; LiteLLM cost header is a cross-check only.
6. Judge and prepare costs are excluded from step metrics but included in budget and diagnostics.
7. Transport retries/timeouts excluded from latency and metrics, reported as rates with abort thresholds; semantic retries included.
8. Interleaved scheduling across variants by default.
9. Export enforces "numbers are measured" (E7) and narrative claims (E6).
10. `placeholder=false` only when every run is live, complete and from a clean tree.
11. Typer CLI (decided; more subcommands than the contract's argparse CLI); heavy deps behind extras.
12. Explicit registry instead of entry points.
13. Aligned with `.planning/infra/spec.md` (confirmed): embeddings (`bge-m3`, 1024 d) and rerank go through the gateway (rerank has a direct TEI fallback); gateway-side Langfuse generations correlated by `traceparent`, lab emits spans; no gateway retries (the lab owns retries); env variable names reused from infra.
14. Budget: committed append-only spend ledger enforces the US$ 5 total; US$ 0.50 default per run; every paid call is ledgered.
15. One pass per sample plus CIs; committed cassettes ≤ 5 samples per variant.
16. Gateway features (fallback, cache) are measurable only in variants that declare them (lesson 8); everywhere else they block export.
