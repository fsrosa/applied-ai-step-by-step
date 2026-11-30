# Cross-plan decisions

Binding decisions that reconcile `.planning/lesson-contract`, `.planning/infra`, `.planning/lab` and `.planning/site`. Where a plan disagrees with this file, this file wins and the plan must be updated.

## User decisions (2026-11-30)

- **Models (OpenCode, cheap and open source first).** LiteLLM aliases:

  | Alias | Upstream model id | Use |
  |---|---|---|
  | `chat-small` | `deepseek-v4.1-flash` | default generator for every lesson |
  | `chat-small-backup` | `glm-5.3-flash` | fallback target (lesson 8), second open model for comparisons (replaced `muse-wonder-1.0`, ~33x pricier input) |
  | `chat-large` | `kimi-k3.1-pro` | only for genuinely complex steps (agents, supervisor, capstone) |
  | `chat-large-backup` | `gpt-6-luna` | fallback for `chat-large` |
  | `judge` | `gpt-6-luna` | LLM-as-judge, Ragas/DeepEval (different family from the generators) |
  | `embed` | `bge-m3` | embeddings (1024 dims) |
  | `rerank` | TEI CPU `BAAI/bge-reranker-base` | reranking |
  | `chat-resilient`, `demo-broken-primary` | as in the infra plan, on top of `chat-small` | lesson 8 only |

  Model ids stay in `infra/litellm/config.yaml` and `lab` config only. `pricing.toml` must carry the real OpenCode prices for these ids.
- **Budget:** hard cap **US$ 5 total** across all lesson runs to start. Default per-lesson cap US$ 0.50 (`--max-usd`). Small samples are fine; the methodology must state sample sizes honestly. The budget guard is mandatory. The user also sets a US$ 5 spend limit in the OpenCode console as a backstop.
- **Visual identity:** "Trace" design system from `.planning/site/design.md` approved. Default theme follows the system preference.
- **Hosting:** Vercel project `applied-ai-step-by-step` (`applied-ai-step-by-step.vercel.app`). The user runs `vercel login`; the orchestrator creates the project via CLI. No analytics.
- **License:** MIT for everything (code and content). Add `LICENSE`.
- **Author block:** Fabrício Rosa, GitHub https://github.com/fsrosa, LinkedIn https://www.linkedin.com/in/f-rosa. Repo is public.
- **Launch:** the system is done when all 9 lessons are `ready` with real measured numbers and the site is deployed.

## Orchestrator decisions

- **Langfuse v4** (current official compose; SDK requires it), not v3. Charter wording "Langfuse" covers it.
- **`OPENCODE_BASE_URL=https://opencode.ai/zen/v1`** (verified to serve `/models` for the ids above). Revisit only if calls fail.
- **BM25** computed in the lab (in-process), pgvector stays plain Postgres.
- **Lab runs on the laptop** against local Docker infra. No media uploads in traces.
- **Lesson 8:** fallback demo via connection-refused primary plus a timeout case if cheap; LiteLLM DB not required unless the lesson plan proves it needs it.
- **Lab CLI:** Typer. **Variance:** one pass per sample plus confidence intervals in `lab report`. **Cassettes:** ≤ 5 samples per variant committed.
- **Lesson 1 scenes** use real BFCL questions, no flight-search analogy.
- **Ragas vs DeepEval:** Ragas for RAG metrics (lessons 2, 9); DeepEval allowed in lesson 4 for the CI regression story. Decided per lesson plan.
- **Metric rounding:** displayed numbers round the **decimal representation** half-up (so `1150 ms → 1.2 s`, `2650 ms → 2.7 s`), identically in Python (`format_value`) and TS, pinned by `contract/fixtures/format-vectors.json`.
- **Contract additions accepted:** `CatalogEntry.summary: str | None`; inline Markdown test vectors fixture shared by Python and TS; §5 wording clarifications from the site plan. Layout lint (link through a third entity) as a warning-level check only.
- **Step URLs:** `?step=<id>` with `replaceState` (as in the site plan).
- **Inline Markdown grammar** is the one in contract spec §2.7 (flat tokens, backslash escapes, no nesting, unmatched markers literal). The site's TS tokenizer must match `contract/fixtures/markdown-vectors.json`; the site plan's nested-formatting proposal is superseded.
- **Formatting in TS** must follow contract spec §5.4 (string-based half-up, never `toFixed`) and pass `contract/fixtures/format-vectors.json`.
- **Contract issues have severity.** The lab's export must fail only on `issue.is_error`; warnings (e.g. `link_crosses_entity`) are printed and should be fixed in authored layouts before publishing.
- **Docker Desktop memory:** must be ≥ 10 GiB before running the full stack (user action).
