# Lab framework change requests from lessons 6–8 (superseded)

Wave 2 deduplicated these requests into `.planning/lab-extensions/spec.md`. The EXT spec is the only source for APIs and tests. This file only maps the old ids.

| Old id | Now | Note |
|---|---|---|
| LCR-1 gateway expectations | EXT-3 (+ EXT-2 proxy params) | `GatewayExpectations(fallback_to, cache, errors_as_data, note)`, `[gateway_demo]` aliases, lab-set cache namespace, cache hits at $0 |
| LCR-2 errors as data | EXT-4 | `ctx.try_chat(...) -> ChatResult \| GatewayError` |
| LCR-3 composite datasets and strata | EXT-5 | `extra_infos`, `FnVariant.strata`, per-stratum `default_sample` |
| LCR-4 derived slices | EXT-6 | |
| LCR-5 prepare lifespan | EXT-7 | |
| LCR-6 tool latency | EXT-11 | tool stage via `ToolMeteringCallback` |
| LCR-7 ordered sequential execution | rejected | `--concurrency 1` exists |
| LCR-8 prose helpers | EXT-19 | `fmt_diag`, `fmt_param`, `differs` |
| LCR-9 extra source digests | EXT-20 | |
| LCR-10 GitHub dataset source | rejected | `HttpFiles` with raw URLs at a commit |
| LCR-11 `agents` extra | EXT-21 | |
| LCR-12 non-streaming option | EXT-23 | contingency only |
| LCR-13 per-lesson roles | config only | `[lessons.<id>.roles]` exists |
