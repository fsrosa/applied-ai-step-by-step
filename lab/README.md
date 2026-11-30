# lab

The lab measures each lesson step on a real dataset and writes `lessons/<id>.json` through the
lesson contract. Every number a lesson shows comes from a cached run. Export recomputes the
numbers from the cache and checks them, and it never calls the network.

Design: [`docs/architecture/lab/lab-framework.md`](../docs/architecture/lab/lab-framework.md).
Plan: [`.planning/lab/`](../.planning/lab/).

## Quick start

```bash
make lab-sync                          # uv sync --project lab --all-extras
make lab-check                         # ruff, ruff format, mypy strict, pytest (offline)
uv run --project lab lab doctor        # what works, what is missing (spends nothing)
uv run --project lab lab list          # lessons, variants, cached runs
```

## Modes

| Mode | Command | Gateway | Ledger | Exported provenance |
|---|---|---|---|---|
| fake | `lab run <id> --fake` | `FakeGateway` + the lesson's `fake_responder`, virtual clock | read only | `placeholder: true` |
| replay | `lab run <id> --offline --sample 5` | recorded cassettes, virtual clock; a miss aborts the run | read only | `placeholder: true` |
| live | `lab run <id>` | LiteLLM (`LITELLM_BASE_URL`), Langfuse when configured | `lab/spend.jsonl` | `placeholder: false` if clean and complete |

- Results are cached in `lab/.cache/runs/<lesson>/<variant>/<config hash>/` (gitignored). A
  rerun only measures the samples that are not cached yet. Growing `--sample` keeps the
  seeded prefix, so the new run only adds samples.
- A fake or replay run never replaces live results unless you pass `--force`. A live run
  replaces fake and replay results for the same configuration.
- Record cassettes during a live run with `--record-cassettes`. Only the first 5 samples per
  variant are kept, in `lab/tests/fixtures/cassettes/<lesson>/`.

### Live runs on OpenCode Go

- Every gateway call (chat, embed, rerank) carries `x-opencode-session` and
  `User-Agent: applied-ai-lab/<version>`. The runner sets one session per sample
  (`lab-<lesson>-<config hash[:12]>-<sample id>`), one for `prepare` and one for warmup, so
  lessons never set it. Sessions are not part of the request or config hash.
- Before a live run, and on any 429, the lab reads the Go allowance from
  `GET /v1/usage` (with `OPENCODE_API_KEY`; the only direct call to the provider). A
  `rate-limited` window stops the run cleanly (exit 2): measured samples stay cached, the
  failing call is not retried, and the message says when the window resets. Rerun then; only
  the missing samples are measured. `lab doctor` shows each window's share.
- `lab/config/pricing.toml` lists `[[surcharge_windows]]`: DeepSeek is billed 2x on weekdays
  01:00-04:00 and 06:00-10:00 UTC. A live `lab run` whose lesson uses a model in a window
  refuses to start inside it; `--allow-peak` runs anyway and marks the manifest
  (`surcharge_window`), and the export notes it. `lab estimate` and `--dry-run` warn when a
  run would cross into a window. `lab report` warns when the gateway billed a surcharge
  multiple.

## Budget

- The caps are US$ 0.50 per run (`LAB_MAX_USD`, `--max-usd`) and US$ 5.00 in total
  (`lab/config/lab.toml`). `LAB_TOTAL_MAX_USD` can only lower the total. There is also a cap
  of 5,000,000 tokens per run.
- Before a run, `lab run` estimates its cost with a 1.5 safety factor and refuses (exit 2)
  if a cap would be crossed. During a live run, it projects the total after 5 samples per
  variant and stops when a cap is hit. Every paid call goes into the committed, append-only
  ledger `lab/spend.jsonl`, which `lab cache prune` never touches.
- `lab estimate <id> [--list-prices]` shows the estimate without running anything.
  `lab budget` shows what has been spent.

## Commands

`list`, `doctor [--probe]`, `budget`, `datasets fetch|verify|lock <id>`, `estimate`,
`run [--fake|--offline] [--sample N] [--variant V] [--max-usd X] [--force] [--sequential]
[--dry-run] [--record-cassettes] [--allow-peak]`, `convert` (Docling cache; needs `make ocr-up`),
`enrich` (Langfuse read-back), `report`, `export [--check-only] [--allow-stale]
[--allow-mixed-commits]`, `publish`, `unpublish`, `cache ls|prune`.

The global options `--lessons-dir`, `--cache-dir` and `--ledger` point the CLI at another
tree. The tests use them with a temp directory.

Exit codes: `0` ok. `1` usage, configuration or export errors. `2` the budget guard refused or
aborted the run (also for a cassette miss, a surcharge window and a spent Go allowance). `3` unhealthy: the transport error rate was too
high, or `doctor` found a failure.

## How to add a lesson

A lesson is one Python package that exposes a `LessonModule`.
[`src/lab/lessons/demo/`](src/lab/lessons/demo/__init__.py) is a complete example with two
variants and tool calling. Use only `lab.lesson_api`, `lab.authoring`,
`lab.domain.metric_defs`, `lab.domain.aggregate` and `lesson_contract.authoring`.

1. **Plan first.** Write a confirmed plan in `.planning/lesson-<id>/`. The lesson id must
   already be in `lessons/catalog.json`. Third-party libraries come from the extras in
   `lab/pyproject.toml` (`retrieval`, `eval` with Ragas 0.4.4 and DeepEval 4.3.6, `agents`
   with LangChain, LangGraph and MCP, `docs` with pypdf and rapidfuzz); `make lab-sync`
   installs them all. Import only what the lesson needs, inside the lesson package.
2. **Dataset.** Write a `DatasetSource` whose `info` is a `DatasetInfo` with `name`, `url`, an
   SPDX `license`, a pinned `revision`, `hf_repo` and `files`. Its `load(fetcher)` calls
   `await fetcher.file(info, name)` and returns samples. A sample has a stable `id` and a
   `stratum` (`""` when the dataset is not stratified). Then run
   `lab datasets lock <id>`. It refuses gated or private sources and license mismatches, and
   it pins the sha256 of each file in `lab/datasets.lock.toml` (committed). `InlineDataset`
   is for small datasets defined in code.
   **Several datasets** (a second population, a corpus of PDFs): give the source an
   `extra_infos` tuple of further `DatasetInfo`s. `lab datasets fetch|verify|lock` admit and
   lock each one, `fetcher.file` reads any of them, and a sample names its own with a
   `dataset` attribute (default: the primary `info.name`). Provenance lists every dataset with
   the number of measured samples drawn from it (0 for a corpus the loader only reads). For
   hosts that ask for politeness (arXiv), set `DatasetInfo(min_interval_s=3.0,
   user_agent="applied-ai-lab/<version> (+<repo url>)")`: downloads are then sequential and
   spaced.
   **Sample sizes per stratum:** `default_sample={"traffic": 60, "guard_eval": 156}` selects a
   seeded prefix of each named stratum (`--sample n` applies per stratum; `stratify` is
   ignored), and `FnVariant(strata=frozenset({"traffic"}))` runs a variant only on those
   strata, so its `sample_size` is its own count.
3. **Variants.** Write one per measured step:
   `FnVariant(id, version, output_type, fn)`. Here `fn(sample, ctx, resources)` is an
   `async` function that returns a pydantic model. Inside it, refer to models only by role:
   - `await ctx.chat("generator", messages, tools=..., tool_choice=..., response_format=...,
     extra={...})`. `extra` adds body keys to one request. Keys an alias always needs go in
     `models.toml` as `[aliases.<alias>.extra]`: they are sent with every call to that alias
     and are part of the config hash. Setting the same key in both places is a
     configuration error that stops the run.
   - `ctx.chat_model("generator")`, a LangChain chat model with `bind_tools` and
     `with_structured_output`, usable inside LangGraph
   - `ctx.embedder.embed(texts)` and `ctx.reranker.rerank(query, docs, top_n)`
   - `ctx.tools.record(name)`, `async with ctx.tools.timed(name)`, or pass
     `ctx.tools.langchain_callback()` as a callback. Each tool run is counted and timed as
     stage `tool`; a tool whose `metadata` has `lab_stage` (lesson 7's handoffs) uses that
     stage name instead
   - `async with ctx.stage("retrieval"):` times a pipeline stage into the record's
     `stages` (rate-limit waits excluded) and opens a child span; gateway calls inside it
     nest under that span in Langfuse. Aggregate with
     `aggregate.stage_latency_p("retrieval", 50)` (per sample) or `pooled=True` (per
     occurrence)
   - `async with ctx.unmeasured():` for an in-variant judge (Ragas). Its time is excluded
     from `wall_ms`, its spend is still ledgered as `judge`. Only the `judge` role may call
     inside, and it must be the variant's last step: a measured call inside or after it
     stops the run with a configuration error
   - `ctx.supports(role, "supports_json_schema_strict")`, which reads the alias flags in `models.toml`
   - **Gateway features (lesson 8 only).** `proxy={...}` on `ctx.chat`, `ctx.try_chat` and
     `ctx.chat_model(..., proxy=...)` sends LiteLLM proxy keys (`cache`, `disable_fallbacks`,
     `guardrails`, `metadata`, `tags`) at the top level of the body; `extra` goes to the
     provider. A variant that relies on a fallback, the gateway cache or failures declares
     `FnVariant(gateway=GatewayExpectations(fallback_to=..., cache=..., errors_as_data=...,
     note=...))` and marks those calls `expect=True`. Covered calls may go only to the
     `[gateway_demo]` aliases in `models.toml`; every other call keeps the strict checks (a
     different served model is E11, a cache hit is E12). A covered fallback passes only to an
     upstream of `fallback_to` with the `x-litellm-attempted-fallbacks` header; for
     `proxy={"cache": {"use-cache": True}}` the lab sets the cache namespace to the
     configuration (`lab-<config hash>`), and only those hits pass. Cache hits cost 0. The
     `note` is appended to provenance. `ctx.try_chat(role, messages, ...)` (needs
     `errors_as_data=True`) makes one attempt and returns a `GatewayError(kind, status,
     message, latency_ms)` for a refused connection, timeout, 429, 5xx, guardrail block or
     other 4xx instead of retrying or raising; the sample stays `ok` and the call costs 0.

   All of these are timed, priced, retried (retry time is excluded from latency), traced and
   ledgered for you. For the estimate, `FnVariant(estimate_fn=...)` returns
   `CallEstimate(prompt_tokens, completion_tokens, role, cached_prompt_tokens=...)` per call;
   claim cached tokens only up to the share a probe run measured (`lab estimate` warns
   otherwise). `LessonModule.prepare_estimate` adds what `prepare` spends as line `prepare`.
   Chat aliases are declared `reasoning = "off"` in `models.toml` (the
   gateway turns reasoning off); `lab doctor --probe` fails an alias that still returns
   reasoning tokens, and `lab report` warns about any. The roles are `generator`, `generator_alt`, `generator_large`, `judge`,
   `embedder` and `reranker`. `lab/config/models.toml` maps them to gateway aliases. Bump
   `version` when the behaviour changes, because `version` is part of the config hash. The
   variant's source code is also fingerprinted in each run's manifest. If the code changed
   after a run, export blocks it as stale (`--allow-stale` accepts the run and adds a note).
4. **Score.** `score(sample, output) -> {"name": bool | float | str}`. It must be pure.
   If it raises, the sample counts as a crash, and a crash blocks export.
5. **Metrics.** Each one is a `MetricSpec(metric_defs.<factory>(), aggregate.<aggregator>)`,
   for example `parse_failure_rate` with `rate("parsed", equals=False)`, `success_rate` with
   `rate("correct")`, `latency_p50` with `latency_p(50)`, `tokens_per_request`, or
   `cost_per_1k`. Their order is the order of the chips on the site.
   **Slices:** `LessonModule.slices=[Slice(id, parent, strata)]` exports a variant's records
   restricted to some strata as a result of its own, without new calls. Steps can be
   measured on a slice id like on a variant; export verifies it the same way.
6. **build_lesson(results) -> Lesson.** This is pure. Spread
   `**lab.authoring.step_fields(results, "<variant>")` into each measured step to fill
   `metrics`, `measurement` and `trace_url`. Steps without a measurement use
   `metrics=lab.authoring.unmeasured(results)`. Always write numbers in prose with
   `fmt_metric(results, variant, metric)`, so the text matches what the site renders. Export
   recomputes every measured number and refuses mismatches (E7).
7. **Claims** (optional) are `Claim(description, holds)`, where `holds(results)` checks a
   statement the prose makes, for example "B is cheaper than A". Live exports enforce them;
   for fake and replay exports they are only warnings.
8. **Documents and enrichment.** Lessons 3 and 9 declare `documents(fetcher)` and run
   `lab convert` under `make ocr-up` so Docling output is cached; `prepare` / `lab run` then
   read the cache without Docling. Lesson 5 declares `enrichment` and uses `lab enrich` so
   export never calls Langfuse. `FnVariant.tracing` controls off / on / sampled spans.
9. **Optional extras.** `prepare(pctx, samples)` builds shared resources such as indexes,
   cached under `lab/.cache/artifacts/`. `PrepareContext` gives `llm`, `embedder`,
   `reranker`, `vector_store`, `keyword_index`, `artifacts`, `roles`, `clock`, `files` (the
   verified files of the lesson's locked datasets: `await pctx.files.file(info, name)`) and
   `postgres_url` (the lab Postgres in live mode, `None` in fake and replay, for LangGraph
   checkpointers). Its calls are ledgered as `prepare` spend, outside step metrics.
   **Selection rule:** `prepare` receives only the selected samples, but `artifacts` is keyed
   by lesson, `prepare_version` and dataset revision, not by selection. Anything cached there
   must be built from the full pinned files (`files`), never from `samples`.
   `lifespan(pctx, prepared)` is an async context manager for run-long resources (a
   LangGraph checkpointer pool, MCP sessions): the runner enters it after `prepare` and
   closes it however the run ends, and the variants get what it yields as `resources`.
   `pctx.vector_store(name, dim, exact=True)` makes a pgvector store without an HNSW index:
   use it whenever a search asks for more than 40 rows or filters with `where` (an HNSW
   search returns at most 40 rows and filters after the scan; a non-exact store refuses
   `k > 40`). In-memory stores are always exact. Bump `prepare_version` when you change it.
   `fake_responder` makes `--fake` previews useful. `reference_date` pins `ctx.today`.
   `pctx.prompts` is the PromptRegistry (Langfuse live, in-memory offline); `pctx.converter`
   reads the conversion cache when the lesson declares `documents`.
10. **Register** the module in `lab/src/lab/lessons/__init__.py` under `REGISTRY`. A test
   checks that `REGISTRY` stays a subset of the catalog.
11. **Preview offline.** Run `lab run <id> --fake`, then `lab export <id>` (placeholder numbers;
    never commit them as final), then `make contract-check`.
12. **Go live.** Run `lab doctor --probe`, then `lab estimate <id>` (outside the surcharge
    windows), then `lab run <id>`,
    `lab report <id>` and `lab export <id>`. Commit the lesson JSON together with the
    `lab/spend.jsonl` lines. When the numbers are final, run `lab publish <id>`.

## Tests

`make lab-test` runs offline: sockets are disabled. Tests marked `pg` (they need
`PGVECTOR_URL`) and `live` are deselected by default. Run them with
`uv run --project lab pytest lab/tests -m pg --allow-hosts=127.0.0.1,localhost`.
