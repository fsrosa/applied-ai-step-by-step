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

## Lesson-plan decisions (wave 2)

- **Prices:** measure and record the prices in effect on the run date (DeepSeek promo included); `pricing.toml` carries list prices too. Sample sizes are sized by a probe to fit the per-lesson cap; if the promo ends, re-estimate and shrink samples rather than switch models. Prose states sample sizes.
- **Reasoning:** reasoning is OFF for every measured call unless a lesson step is explicitly about it. Per-alias request extras in the gateway/lab config plus a `lab doctor` probe asserting zero reasoning tokens (lesson 1-5 CR-L2).
- **`chat-small-backup` is `glm-5.3-flash`** (user decision). Lesson 8 keeps the fallback story with it; the "backup is pricier" angle is dropped. `muse-wonder-1.0` is not used anywhere.
- **`chat-large` unused** in lessons 1-5 and 9 is fine. Use it only where a plan shows the small model fails a genuinely complex step.
- **Docling:** approved as an opt-in compose profile `ocr` (docling-serve-cpu with RapidOCR), shared by lessons 3 and 9, needed only for one-off ingestion. If Docker memory is tight, `make ocr-up` stops the Langfuse stack and TEI first, and `ocr-down` restores them.
- **Lesson 3:** add more image-only/scanned pages (CPU time only) so the OCR step has an honest, visible effect; if the gain is still small, the prose says so.
- **Capstone:** ingest arXiv PDFs with the planned automatic fallback to Qasper text; keep the 50/50 answerable/unanswerable split and state that it overstates real prevalence.
- **Ragas:** pin the current Ragas release and use its current answer metric (`FactualCorrectness` if `AnswerCorrectness` is legacy). DeepEval pinned for lesson 4.
- **Lesson 4:** SummEval label cut (5.0 vs <= 3.0) accepted and disclosed; rerun at temperature 0; G-Eval without logprob weighting. Cassettes may include SummEval text (MIT, mteb/summeval).
- **Lesson 5:** prefer LiteLLM-created generations linked to prompt versions if the 1-hour spike works, else app-created generations with the gateway callback disabled via env switch for that run. If accuracy rises with prompt v2, the tradeoff framing is fine.
- **Lessons 6-7:** scripted reviewer is acceptable when the prose discloses it; 12 tasks (lesson 6) and 16-24 goals (lesson 7) are fine.
- **Lesson 8:** LLM classifier runs in the app and its cost counts; rate limits explained, not measured; population change between traffic and guard steps is stated in prose. If the "never answers" address refuses inside Docker, add a tiny stub service.
- **OpenCode access (verified live 2026-11-30):** the key authenticates through LiteLLM. Free models (`*-free`, `big-pickle`) return `FreeUsageLimitError` outside the OpenCode client, so they are unusable for the lab. Paid models bill pay-as-you-go "OpenCode Models credits"; OpenCode Go does not cover them. Cloudflare rejects generic HTTP-library user agents (error 1010, seen with Python urllib): any direct call to OpenCode must send its own `User-Agent` (LiteLLM's default passes).
- **Provider is OpenCode Go (user subscribed, 2026-11-30), verified live.** Base URL `https://opencode.ai/inference/go/openai/v1` (OpenAI-compatible chat + embeddings), same `OPENCODE_API_KEY`. Workspace region "Global" enabled for DeepSeek. Every request must send `User-Agent: applied-ai-lab/<version>` and `x-opencode-session: <stable id per conversation/sample>`. Usage limits: 5-hour window = 20% of the monthly allowance, weekly = 50%; check `GET https://opencode.ai/inference/go/v1/usage`; the lab must pace runs and stop cleanly on `rate-limited`.
- **Go gateway facts (verified by infra, 2026-11-30):** `x-opencode-session` is mandatory (HTTP 400 `MissingSessionID` otherwise); the gateway forwards it, so the lab sends one per sample on every chat and embedding call. Streamed responses carry no `usage.opencode`, so the lab cross-checks `list_cost` only where available and otherwise relies on LiteLLM's `cost`. The Go allowance drains faster than list price for the judge (`gpt-6-luna` ≈ 4×): budget allowance with the judge in mind. DeepSeek is billed at 2× list on weekdays 01–04 and 06–10 UTC: the lab records the run window and avoids those hours for measured runs.
- **Embeddings:** `embed` = `qwen3-embedding-8b` with `dimensions: 1024` (bge-m3 is not on Go). Vector columns stay `vector(1024)`.
- **Reasoning off:** send `reasoning_effort: "none"` on every measured chat call (verified to give 0 reasoning tokens on deepseek-v4.1-flash, glm-5.3-flash, kimi-k3.1-pro, gpt-6-luna).
- **Cost metric:** priced from token usage with the Go **list** prices per model (as returned by `https://opencode.ai/inference/go/v1/models`); each response also returns `usage.opencode.list_cost`, which the lab records and cross-checks against its own computation. Prose says costs are at list price.
- **OpenRouter as second provider (user decision, 2026-11-30).** The user's OpenRouter account uses Google BYOK for Gemini. `OPENROUTER_API_KEY` in `.env` (provided later; everything must work without it, and `lab doctor` / smoke report it as skipped). Base URL `https://openrouter.ai/api/v1`. Send `HTTP-Referer: https://github.com/fsrosa/applied-ai-step-by-step` and `X-Title: Applied AI, Step by Step`. Pin `provider: {only: ["google-ai-studio" or the BYOK provider], allow_fallbacks: false}` so measured calls never silently switch provider. Reasoning off.
  - `chat-small-backup` = `google/gemini-3.1-flash-lite` via OpenRouter (replaces `glm-5.3-flash`). Lesson 8's fallback becomes a real cross-provider fallback (OpenCode → OpenRouter/Gemini) in addition to the deliberately broken primary.
  - `chat-alt` = `google/gemini-3.1-flash-lite` via OpenRouter, a different model family for comparisons in any lesson that wants one.
  - Cost metric uses OpenRouter list prices (from `https://openrouter.ai/api/v1/models`), regardless of BYOK billing; prose says so.
  - Verified live 2026-11-30: key works; `provider: {only: ["google-ai-studio"], allow_fallbacks: false}` + `reasoning: {effort: "none"}` returns from "Google AI Studio" with `is_byok: true`, 0 reasoning tokens; strict `json_schema` and tool calls work. Google AI Studio returns intermittent **503 "high demand"** (1 of 4 calls): the lab's transport retry must handle it, and lesson 8 may use these real 503s as evidence.
  - `gemini-4-hydrogen` is not used (US$ 1.50/7.50 per 1M, mid-tier).
- **Wave-2 review answers (orchestrator):** Go changes are committed. OpenRouter key is present; pin slug `google-ai-studio`. Lesson 8 may restore claim C4 ("the backup costs more per request") as a measured claim, since the Gemini backup is pricier at list price; the prose states it as measured, not assumed. Go allowance per month on the $10 plan, per model: deepseek-v4.1-flash $100, kimi-k3.1-pro $60, glm-5.3-flash $60, gpt-6-luna $15, qwen3-embedding-8b $10 (shared allowance, 5-hour window = 20%, weekly = 50%); the lab reads `/v1/usage` before each run and paces judge-heavy lessons (2, 4, 9) into separate windows if needed.
- **Trace links:** `trace_url` stays null until a public Langfuse exists.
- **Vercel (set up 2026-11-30):** project `applied-ai-step-by-step` (team `fabrcio-rosas-projects`), Root Directory `site`, files outside root included, Node 22.x, Astro; GitHub repo connected (pushes to `main` deploy production). System env vars are not exposed, so `CONTENT_MODE` is set explicitly per environment (`preview` / `production`). CLI deploys run from the repo root with `--archive=tgz`; `.vercelignore` uploads only `site/`, `lessons/`, `contract/{ts,fixtures,package.json}`. Production is live at https://applied-ai-step-by-step.vercel.app (all lessons `coming_soon` until the lab publishes).
- **Docker Desktop now has 15.6 GiB / 18 CPUs (2026-11-30):** Docling can run alongside the full stack; `make ocr-up` does not need to stop Langfuse or TEI (keep the stop-fallback only as an option for the VPS).
- **Docker Desktop memory:** must be ≥ 10 GiB before running the full stack (user action).
