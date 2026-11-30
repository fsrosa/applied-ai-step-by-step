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
[--dry-run] [--record-cassettes]`, `report`, `export [--check-only] [--allow-stale]
[--allow-mixed-commits]`, `publish`, `unpublish`, `cache ls|prune`.

The global options `--lessons-dir`, `--cache-dir` and `--ledger` point the CLI at another
tree. The tests use them with a temp directory.

Exit codes: `0` ok. `1` usage, configuration or export errors. `2` the budget guard refused or
aborted the run (also for a cassette miss). `3` unhealthy: the transport error rate was too
high, or `doctor` found a failure.

## How to add a lesson

A lesson is one Python package that exposes a `LessonModule`.
[`src/lab/lessons/demo/`](src/lab/lessons/demo/__init__.py) is a complete example with two
variants and tool calling. Use only `lab.lesson_api`, `lab.authoring`,
`lab.domain.metric_defs`, `lab.domain.aggregate` and `lesson_contract.authoring`.

1. **Plan first.** Write a confirmed plan in `.planning/lesson-<id>/`. The lesson id must
   already be in `lessons/catalog.json`.
2. **Dataset.** Write a `DatasetSource` whose `info` is a `DatasetInfo` with `name`, `url`, an
   SPDX `license`, a pinned `revision`, `hf_repo` and `files`. Its `load(fetcher)` calls
   `await fetcher.file(info, name)` and returns samples. A sample has a stable `id` and a
   `stratum` (`""` when the dataset is not stratified). Then run
   `lab datasets lock <id>`. It refuses gated or private sources and license mismatches, and
   it pins the sha256 of each file in `lab/datasets.lock.toml` (committed). `InlineDataset`
   is for small datasets defined in code.
3. **Variants.** Write one per measured step:
   `FnVariant(id, version, output_type, fn)`. Here `fn(sample, ctx, resources)` is an
   `async` function that returns a pydantic model. Inside it, refer to models only by role:
   - `await ctx.chat("generator", messages, tools=..., tool_choice=..., response_format=...)`
   - `ctx.chat_model("generator")`, a LangChain chat model with `bind_tools` and
     `with_structured_output`, usable inside LangGraph
   - `ctx.embedder.embed(texts)` and `ctx.reranker.rerank(query, docs, top_n)`
   - `ctx.tools.record(name)`, or pass `ctx.tools.langchain_callback()` as a callback
   - `ctx.supports(role, "supports_json_schema_strict")`, which reads the alias flags in `models.toml`

   All of these are timed, priced, retried (retry time is excluded from latency), traced and
   ledgered for you. The roles are `generator`, `generator_alt`, `generator_large`, `judge`,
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
6. **build_lesson(results) -> Lesson.** This is pure. Spread
   `**lab.authoring.step_fields(results, "<variant>")` into each measured step to fill
   `metrics`, `measurement` and `trace_url`. Steps without a measurement use
   `metrics=lab.authoring.unmeasured(results)`. Always write numbers in prose with
   `fmt_metric(results, variant, metric)`, so the text matches what the site renders. Export
   recomputes every measured number and refuses mismatches (E7).
7. **Claims** (optional) are `Claim(description, holds)`, where `holds(results)` checks a
   statement the prose makes, for example "B is cheaper than A". Live exports enforce them;
   for fake and replay exports they are only warnings.
8. **Optional extras.** `prepare(pctx, samples)` builds shared resources such as indexes,
   cached under `lab/.cache/artifacts/`. `fake_responder` makes `--fake` previews useful.
   `reference_date` pins `ctx.today`.
9. **Register** the module in `lab/src/lab/lessons/__init__.py` under `REGISTRY`. A test
   checks that `REGISTRY` stays a subset of the catalog.
10. **Preview offline.** Run `lab run <id> --fake`, then `lab export <id>` (placeholder numbers;
    never commit them as final), then `make contract-check`.
11. **Go live.** Run `lab doctor`, then `lab estimate <id>`, then `lab run <id>`,
    `lab report <id>` and `lab export <id>`. Commit the lesson JSON together with the
    `lab/spend.jsonl` lines. When the numbers are final, run `lab publish <id>`.

## Tests

`make lab-test` runs offline: sockets are disabled. Tests marked `pg` (they need
`PGVECTOR_URL`) and `live` are deselected by default. Run them with
`uv run --project lab pytest lab/tests -m pg --allow-hosts=127.0.0.1,localhost`.
