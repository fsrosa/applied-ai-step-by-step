# Resume point (2026-11-30, ~13:30 BRT)

The user stopped because the Opus usage limit ran out and switched to Grok. They will say **"continue de onde parou"**. Read this file, then `.planning/decisions.md` (binding), then continue. Do not replan. Do not restart work that is already committed.

The background subagents were terminated by the model switch. No subagent processes were still alive (Cursor itself had just been restarted; the only agent in this repo was the orchestrator). A stale empty `lab/.cache/run.lock` was removed.

## What the project is

Portfolio site "Applied AI, Step by Step": 9 independent lessons. A Python lab measures real runs and exports `lessons/<id>.json`. An Astro site only replays those files. The contract in `contract/` is the boundary. Charter: `AGENTS.md`.

## Done and on main (pushed)

- Contract implemented (`make contract-check`), schema v1, formatting + markdown golden vectors, `py.typed`.
- Site implemented (`make site-check`) and **live** at https://applied-ai-step-by-step.vercel.app. GitHub auto-deploys `main`. All catalog entries are still `coming_soon`. `CONTENT_MODE` is set per Vercel environment. CLI deploys from the repo root with `--archive=tgz`.
- Infra up: Langfuse v4, pgvector :5433, LiteLLM :4000, TEI rerank :8080. Docling is opt-in (`make ocr-up`, port 5001) and was left stopped. Smoke 33/33.
- Gateway: OpenCode Go (`OPENCODE_BASE_URL=https://opencode.ai/inference/go/openai/v1`) plus OpenRouter Gemini (`chat-small-backup` and `chat-alt` = `google/gemini-3.1-flash-lite`, provider pinned to `google-ai-studio`). Both keys are in `.env` (never commit it).
- Lab framework + extensions EXT-1 through EXT-13 and EXT-21 and EXT-24 are committed. `lab doctor --probe` passed live. Lessons 1, 2, 4, 6 and 7 were unblocked.
- Plans are confirmed: `.planning/lesson-*/`, `.planning/lab-extensions/`, `.planning/infra-extensions/`, reviews in `.planning/review-wave1.md` and `review-wave2.md`.

## Stopped in the middle (uncommitted, in the working tree)

Do not discard these. Inspect, run their tests, and continue them.

- `lab/src/lab/domain/conversion.py` (new, ~83 lines) and `lab/src/lab/ports.py` (+13 lines): the extensions agent had started group 4 (EXT-14 document conversion). EXT-14, 15, 16, 17, 18, 19, 20, 22, 23 are **not finished**. Lessons 3, 5, 8 and 9 stay blocked until those land.
- Five lesson packages were started and are **not registered, not run live, not exported**:

| Lesson | Package | State when stopped |
|---|---|---|
| structured-outputs-tool-calling | `lab/src/lab/lessons/structured_outputs_tool_calling/` (8 files) | early |
| rag-hybrid-rerank | `lab/src/lab/lessons/rag_hybrid_rerank/` (13 files) | mid |
| evals-llm-judge-ci | `lab/src/lab/lessons/evals_llm_judge_ci/` (16 files) + `lab/tests/lessons/evals_llm_judge_ci/` | furthest: scoring, gate and dataset tests exist; fixture `lab/tests/fixtures/datasets/evals-llm-judge-ci/summeval_5.jsonl` |
| langgraph-agent-hitl | `lab/src/lab/lessons/langgraph_agent_hitl/` (4 files) | early |
| multi-agent-supervisor-mcp | `lab/src/lab/lessons/multi_agent_supervisor_mcp/` (4 files) + `lab/tests/fixtures/datasets/multi-agent-supervisor-mcp/` | early, with a local fixture db |

`lessons/` still contains only `catalog.json`. Nothing has been published.

## How to continue

1. `git status` and read the uncommitted lesson packages before writing anything. Run `make lab-check`. If the partial packages break the suite, fix them in place; do not revert them.
2. Finish the remaining lab extensions (`.planning/lab-extensions/todo.md`, group 4 then 5): EXT-14 `lab convert` + Docling adapter, EXT-15 tracing policy, EXT-16 trace read-back, EXT-17 prompt registry, then EXT-18..23. Commit on `lab/` paths only.
3. Resume the five lessons above, one agent each, from their existing files. Each lesson: finish the package, tests, `lab estimate`, a probe, the full live `lab run`, revise prose if a claim fails, `lab export` to `lessons/<id>.json`, `lesson-contract check` with zero errors, screenshots via the site preview build. Register each lesson in `lab/src/lab/lessons/__init__.py` (one line, re-read before editing). Do **not** run `lab publish`.
4. Then implement lessons 3 (`chunking-ocr-ingestion`, needs `make ocr-up`), 5 (`observability-langfuse`), 8 (`production-gateway`; guardrails are opt-in body keys `l8-injection-heuristic` and `l8-output-canary`; `L8_CANARY` is in `.env`) and 9 (`capstone-document-qa`).
5. The orchestrator reviews each exported lesson and flips that catalog entry to `ready` (single writer of `lessons/catalog.json`).
6. Independent `/review-wap` and `/security-audit-wap`, then the launch checklist in `.planning/site/launch.md` (LinkedIn post draft is there).

## Rules that are easy to break

- Live runs go through LiteLLM only. Send `x-opencode-session` (the lab does this since EXT-24). Reasoning stays off.
- Do not start measured runs on weekdays 01:00–04:00 or 06:00–10:00 UTC (DeepSeek is billed at 2×). Check `GET https://opencode.ai/inference/go/v1/usage` first; stop cleanly if `rate-limited`.
- Budget: US$ 0.50 per lesson, US$ 5 total, tracked in `lab/spend.jsonl`. Cost shown on the site is **list price**, not what the subscription deducts. The judge `gpt-6-luna` drains the Go allowance about 4× its list price.
- Only one `lab run` at a time (run lock). Keys live in `.env`. Never commit `.env`, `infra/data/` or `lab/.cache/`.
- Docker has 15.6 GiB. The stack is already running; do not reset it.
- Site code is done. Lesson agents fix layout in their own scene JSON, not in `site/`.
