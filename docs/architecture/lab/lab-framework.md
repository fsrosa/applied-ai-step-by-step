# Architecture: Lab Framework

The lab measures lessons and exports them as contract-valid JSON. It depends on the contract package and on self-hosted services (LiteLLM gateway, Langfuse, Postgres + pgvector) only through interfaces. The site never touches the lab; it reads `lessons/*.json`.

## Component view

```mermaid
flowchart LR
    subgraph entry["Entrypoints"]
        cli["lab CLI<br/>list, doctor, datasets, estimate,<br/>run, report, export, publish, cache"]
    end

    subgraph lessons["Lesson modules (extension points)"]
        lm["LessonModule<br/>dataset, variants, score,<br/>metrics, claims, build_lesson"]
    end

    subgraph orch["Orchestration"]
        runner["Runner<br/>sampling, interleaving,<br/>concurrency, budget guard"]
        ctx["RunContext +<br/>metered gateway"]
        export["Exporter"]
        publish["Publisher"]
        estimate["Estimator"]
        doctor["Doctor"]
    end

    subgraph domain["Pure derivers"]
        stats["stats, cost,<br/>retrieval metrics"]
        agg["aggregation"]
        verify["verification<br/>(measured numbers,<br/>claims, staleness)"]
        prov["provenance"]
        budget["budget, sampling,<br/>hashing, scheduling"]
    end

    subgraph adapters["Adapters"]
        gw["Chat gateway<br/>live | replay | fake"]
        lc["LangChain chat model<br/>over the gateway"]
        emb["Embedder / Reranker<br/>gateway | direct TEI | fake"]
        stores["Vector store (pgvector | memory)<br/>Keyword index (BM25)"]
        tracer["Tracer<br/>Langfuse | no-op"]
        ds["Dataset fetcher<br/>(Hugging Face, HTTP)"]
        cache["Result store<br/>(lab/.cache)"]
        ledger["Spend ledger<br/>(lab/spend.jsonl, committed)"]
        cio["Contract I/O<br/>(lessons/, catalog)"]
    end

    subgraph ext["External"]
        litellm["LiteLLM gateway"]
        langfuse["Langfuse"]
        pg["Postgres + pgvector"]
        hf["Hugging Face Hub"]
        contract["lesson_contract"]
        files["lessons/*.json"]
    end

    cli --> runner & export & publish & estimate & doctor
    runner --> lm
    lm -->|variants use| ctx
    ctx --> gw & emb & tracer & ledger
    runner -->|ledger total| ledger
    lc --> ctx
    runner --> budget & cache & ds
    export --> agg & verify & prov & cache & lm & cio
    publish --> cio
    agg --> stats
    gw --> litellm
    emb --> litellm
    stores --> pg
    tracer --> langfuse
    ds --> hf
    cio --> contract & files
    lm -->|build_lesson uses| contract
```

Rules of the picture:
- Lesson modules provide the only lesson-specific code. Variants reach the outside world only through the run context; scoring and lesson building are pure.
- Every model call (direct, LangChain, LangGraph, Ragas judge) goes through the one metered gateway, which times it, records tokens, attributes cost to a role, emits a trace observation and can be recorded or replayed.
- The exporter reads only the result store. It never calls a model.

## Run flow

```mermaid
sequenceDiagram
    autonumber
    actor A as Author
    participant CLI as lab run
    participant R as Runner
    participant D as Datasets
    participant S as Result store
    participant B as Budget guard
    participant V as Variant (lesson)
    participant G as Metered gateway
    participant L as LiteLLM
    participant T as Langfuse

    A->>CLI: run lesson --sample 200
    CLI->>R: lesson module + options
    R->>D: load pinned dataset (verify checksums)
    R->>R: select sample (seeded prefix), config hash per variant
    R->>S: which samples are already cached?
    R->>B: estimate remaining cost vs per-run cap and ledger total
    alt estimate over either cap
        B-->>CLI: abort before any call
    end
    R->>G: warmup calls (unmeasured)
    loop interleaved (variant, sample), bounded concurrency
        R->>T: open trace (lesson, variant, run, sample)
        R->>V: run(sample, context)
        V->>G: chat / embed / rerank
        G->>L: streaming request
        L-->>G: chunks + usage
        L--)T: generation (usage, cost) nested under the sample trace via traceparent
        G->>G: price the call, append it to the spend ledger
        G-->>V: result (timed)
        V-->>R: output
        R->>R: score(sample, output) (pure)
        R->>S: append sample record
        R->>B: projected and actual spend
        alt over limit
            B-->>R: stop new work, mark run aborted
        end
    end
    R->>S: write manifest (complete)
    R->>T: flush
    CLI-->>A: summary per variant
```

## Export flow

```mermaid
flowchart TD
    start(["lab export lesson"]) --> hashes["Compute current config hash per variant"]
    hashes --> load["Load runs from cache"]
    load --> health{"Complete, healthy,<br/>fresh, same commit?"}
    health -- no --> fail(["Fail with issues"])
    health -- yes --> agg["Aggregate metrics per variant<br/>(percentiles, rates, cost per 1k)"]
    agg --> prov["Build provenance<br/>(placeholder only if any run not live)"]
    prov --> results["Lesson results"]
    results --> claims{"Narrative claims hold?"}
    claims -- no --> fail
    claims -- yes --> build["build_lesson(results)<br/>(contract validates on construction)"]
    build --> verify{"Step numbers equal measurements?<br/>Provenance unchanged?"}
    verify -- no --> fail
    verify -- yes --> write["Write canonical lessons/id.json"]
    write --> check{"Contract check passes?"}
    check -- no --> fail
    check -- yes --> done(["Exported"])
```

## Run lifecycle

```mermaid
stateDiagram-v2
    [*] --> planned: run requested
    planned --> refused: estimate over limit
    planned --> running: estimate within limit
    running --> aborted: budget hard stop or projection over limit
    running --> aborted: transport error rate over threshold
    running --> complete: all selected samples recorded
    aborted --> running: resumed (cached samples skipped)
    complete --> running: sample size increased (new samples only)
    complete --> stale: variant version, params, models or dataset changed
    stale --> running: re-run under the new configuration
    complete --> exported: lab export
    exported --> published: lab publish (real data only)
    refused --> [*]
```

## Data at rest

| Location | Committed | Content |
|---|---|---|
| `lab/config/models.toml` | yes | Model roles, gateway aliases, capabilities, rate limits. |
| `lab/config/pricing.toml` | yes | Versioned prices per upstream model, with sources. |
| `lab/config/lab.toml` | yes | Concurrency, timeouts, retries, budget limits, thresholds, provider choices. |
| `lab/datasets.lock.toml` | yes | Dataset revisions and file checksums. |
| `lab/spend.jsonl` | yes | Append-only spend ledger; the US$ 5 total cap is enforced against it. Never pruned; excluded from the dirty-tree check. |
| `lab/.cache/datasets/` | no | Downloaded public datasets plus license metadata. |
| `lab/.cache/runs/` | no | Run manifests and per-sample records: the measurement of record. |
| `lab/.cache/artifacts/` | no | Prepared resources (e.g. embedded tool catalogs). |
| `lab/tests/fixtures/` | yes | Recorded model responses, tiny attributed dataset subsets, recorded results. |
| `lessons/<id>.json`, `lessons/catalog.json` | yes | Exported lessons and the catalog; validated by the contract. |

## Infra coupling

- Model access: OpenAI-compatible LiteLLM endpoint; the lab uses roles mapped to gateway aliases and resolves upstream model names from the gateway at run time. The gateway does no retries of its own, so the lab's retry accounting is the only one and latency stays honest.
- Embeddings and rerank: both behind the gateway by default (embeddings from the upstream provider, 1024-dimension vectors; rerank from a CPU reranker container), with a direct reranker path as fallback. Selected by configuration; lesson code is unchanged.
- Tracing: the lab opens one Langfuse trace per sample (it knows lesson, variant and sample) and passes the trace context to the gateway, whose own Langfuse logging records each model call inside that trace. Exactly one side records model calls, so there are no duplicates.
- Fallbacks and caching on the gateway are never allowed to touch measured calls: the lab checks every call's serving model and cache status. The only exception is a lesson 8 variant that declares the gateway feature it demonstrates; there the fallback or cache hit is the measurement.
- Postgres + pgvector on port 5433 for retrieval lessons; tests that need it are skipped when it is not reachable.

## As built (2026-11-30)

The framework is implemented in `lab/`. How to add a lesson: [`lab/README.md`](../../../lab/README.md). Where the code differs from the plan:

- **Gateway client.** `LiteLLMGateway` uses plain `httpx` with a small SSE reader instead of the `openai` SDK. `openai` 3.x ships its own HTTP stack (`httpx2`), which `respx` cannot mock. The behaviour is unchanged: always streamed, usage from the final chunk, a stream without usage counts as a transport error, TTFT is the first content or tool-call delta, and the `traceparent` header comes from the current sample.
- **Composition root.** `lab/wiring.py` builds the dependencies for each mode: fake, replay, live, and offline (export, report and estimate, which have no gateway at all). `cli.py` only parses arguments and renders output. `lab doctor` lives in `lab/doctor.py`.
- **Call scope.** A context variable (`ports.CALL_SCOPE`) carries the lesson, variant, sample index and `traceparent` for each sample task. The live gateway reads it for the trace header. The cassette recorder reads it to keep only the first N samples.
- **Fatal gateway errors.** `FatalGatewayError` aborts the whole run with exit code 2 instead of recording a crash for one sample. A replay cassette miss raises it.
- **Mode transitions.** A fake or replay run refuses to replace live results unless `--force` is given. A live run resets fake and replay results for the same configuration.
- **Upstreams in the config hash** come from `models.toml`, so export stays offline. Live runs check them against the gateway's `/model/info` before spending anything.
- **Claims** are reported but not enforced on placeholder (fake or replay) data. Live exports enforce them.
- **Export** refuses lessons that are not in the target catalog before writing anything. Framework examples (`demo-lesson`) therefore can never land in `lessons/`.
- **Lesson API additions:** `LessonModule.fake_responder` (offline previews), `reference_date` (pins `ctx.today`) and `LessonResults.metrics` (chip definitions in order).
- **Datasets** are keyed in `lab/datasets.lock.toml` by source (Hugging Face repo or URL), not by lesson, so lessons can share a dataset.
- **Confidence intervals:** Wilson for rates, and a seeded percentile bootstrap with 500 resamples for everything else.

## Extensions for lessons 1–9

Plan: [`.planning/lab-extensions/`](../../../.planning/lab-extensions/). Built so far:

- **OpenCode Go sessions (EXT-24).** A context variable (`ports.GATEWAY_SESSION`) carries the session id: one per sample, one for `prepare`, one for warmup, one per `lab doctor` probe. The live gateway sends it as `x-opencode-session` on chat, embed and rerank calls, with `User-Agent: applied-ai-lab/<version>`. Sessions are not hashed, so they never change a config or request hash.
- **Allowance stop (EXT-24).** `adapters/opencode_usage.py` reads `GET /v1/usage` (pure parsing in `domain/opencode_go.py`). A live run reads it before starting; the gateway reads it on any 429. A `rate-limited` window raises `ProviderQuotaExhausted`, a `FatalGatewayError`: no retry, the run aborts with exit 2, measured samples stay cached. A 429 body that names the allowance stops without the usage read; other 429s stay retryable.
- **Surcharge windows (EXT-24).** `pricing.toml [[surcharge_windows]]` (pure interval checks in `domain/surcharge.py`). Live runs refuse to start inside a window that applies to one of the lesson's upstream models, unless `--allow-peak`, which records `RunManifest.surcharge_window`. Estimates warn when a run's projected duration (`estimate.projected_duration_s`) crosses one.
- **Reasoning off (EXT-1).** `AliasConfig.reasoning = "off"` per chat alias. `lab doctor --probe` makes one call per such alias and fails on any reasoning token; `lab report` diagnostics add `reasoning_tokens_per_call` and a warning.
- **Alias extras.** `AliasConfig.extra` body keys are merged into every request to the alias (variants, warmup, doctor) and recorded in `RunConfig.alias_extras`. That field and any later additive field are dropped from the hash while they hold their default, so existing config and request hashes do not change.
- **Prepare additions (EXT-8).** `PrepareContext.clock`, `files` (the dataset fetcher), `reranker` (metered as `prepare` spend) and `postgres_url` (live only).
- **Dependency extras (EXT-21).** `retrieval`, `eval`, `agents`, `docs`; `make lab-sync` and `make lab-check` install them all.
- **Stages (EXT-11).** `ctx.stage(name)` records durations in `SampleRecord.stages` (net of time excluded meanwhile) and moves `CALL_SCOPE.traceparent` and lab-emitted generations to the stage span through a context variable, so concurrent stages inside one sample stay separate. Tool runs (`ToolMeter.timed`, `ToolMeteringCallback`) are stages too. `aggregate.stage_latency_p` sums per sample or pools occurrences.
- **Unmeasured blocks (EXT-12).** `ctx.unmeasured()` adds its time to `excluded_ms`. The meters reject non-overhead roles inside and after it with `ConfigError`, which stops the run.
- **Exact vector search (EXT-13).** `vector_store(name, dim, *, exact=False)` (`ports.VectorStoreFactory`). Exact pgvector stores create no HNSW index and turn index scans off on their connection; approximate stores refuse `k > 40` (pgvector's default `hnsw.ef_search`) instead of `lab doctor` warning, since lessons do not declare `k` statically.
- **Estimates (EXT-9, EXT-10).** `CallEstimate.cached_prompt_tokens` is priced at the cached rate; the estimate warns when the assumed cached share exceeds the variant's last measured share. `LessonModule.prepare_estimate` adds a `prepare` line.
- **Lifespan (EXT-7).** `LessonModule.lifespan(pctx, prepared)` wraps execution in `async with`; its yield is the variants' `resources`.
- **Proxy parameters (EXT-2).** `ChatRequest.proxy` (keys limited to `domain/types.PROXY_KEYS`) is sent as top-level body keys, `extra` stays in `extra_body`. `proxy` is part of the request hash; additive config and request fields are dropped from hashes while they hold their defaults, so older hashes are unchanged.
- **Gateway expectations (EXT-3).** `domain/gateway.GatewayExpectations` replaces `gateway_features` (kept as a deprecated mapping) and is part of `RunConfig.gateway`. A call marked `expect=True` is `CallRecord.covered`; it must go to a `[gateway_demo]` alias. E11 accepts a covered call served by an upstream of `fallback_to` with `attempted_fallbacks ≥ 1` (from `x-litellm-attempted-fallbacks`); E12 accepts a covered hit in the namespace `lab-<config hash>`, which the context sets itself. Cache hits and error calls are priced at 0. Fallback targets that are not roles are added to the variant's `upstreams`. Warmup skips `[gateway_demo]` aliases.
- **Errors as data (EXT-4).** `ctx.try_chat` calls `MeteredGateway.try_complete`: one attempt, no lab retry; `TransportError` and the typed `ports.GatewayHttpError(status, body)` become a recorded `GatewayError` classified by the pure `classify_gateway_error`. Fatal errors (the Go allowance) still raise.
- **Composite datasets (EXT-5).** `lesson_api.dataset_infos(source)` is `info` plus the optional `extra_infos`; `orchestration/datasets.for_each_dataset` admits and locks each. `SampleRecord.dataset` records a sample's dataset for provenance. `domain/sampling.select_per_stratum` serves a mapping `default_sample`; each variant's `strata` restricts its own selection, which is what its manifest lists. `DatasetSources` routes infos with `min_interval_s`/`user_agent` to a matching sequential `HttpFiles`.
- **Slices (EXT-6).** `LessonModule.slices` are validated when the module is built (no collision with a variant, no slice of a slice, known parent). Export derives one `VariantResult` per slice from the parent's records; run checks (E1–E5, E11–E12) apply to the parent only.
