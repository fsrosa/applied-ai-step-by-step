# Applied AI, Step by Step

Interactive portfolio of applied AI engineering solutions. Each lesson is an animated diagram the reader steps through, with live metrics that change at every step. Inspired by the interaction model of https://designed-to-scale.vercel.app/ (system design course), but framed as "solutions I have built", not a course. Audience: LinkedIn readers and interviewers for AI / Applied AI Engineer roles.

This file is the project charter. Every agent working in this repo reads it first. Shared engineering standards live in `~/.claude/skills/shared/constitution.md`; this file adds repo-specific rules on top.

## Non-negotiable decisions

- **Language:** everything user-facing (site copy, lesson content, README) is in English.
- **Monorepo layout:**
  - `contract/` — the lesson contract: Pydantic models (source of truth), generated JSON Schema, generated TypeScript types.
  - `lab/` — Python (uv). Runs each lesson's step variants offline against real LLMs, logs to Langfuse, and exports `lessons/<id>.json`.
  - `lessons/` — exported lesson JSON files, committed. The only thing the site consumes.
  - `site/` — Astro + React islands. Static. Only REPLAYS lesson JSON. No live LLM calls, no backend.
  - `infra/` — Docker Compose for self-hosted services.
- **The contract decouples site and lab.** Site and lab agents work in parallel against the contract and never depend on each other's code. Changing the contract requires updating the Pydantic models, regenerating schema + TS types, and validating every file in `lessons/` in the same commit.
- **Stack (lab):** LangChain, LangGraph, Langfuse, Ragas and/or DeepEval, Postgres + pgvector, FastAPI where a service is needed. BAML appears at most as a comparison inside one lesson.
- **LLM access:** always through the LiteLLM gateway (OpenAI-compatible). Upstream provider is the OpenCode Zen API (OpenAI-compatible), configured via `.env` (`OPENCODE_API_KEY`, `OPENCODE_BASE_URL`). No local models (target VPS has no GPU). Model names are configuration, never hard-coded in lesson logic.
- **Infra:** 100% self-hosted via Docker Compose: Langfuse (Postgres, ClickHouse, Redis, MinIO), Postgres + pgvector, LiteLLM. Runs locally until the VPS is available.
- **Hosting:** the site deploys to Vercel as a static build.
- **Langfuse trace links** are an optional field in the contract; the site hides the link when absent (no public Langfuse yet).
- **Visual identity:** our own identity. Do not copy the reference site's palette (beige `#f4ebe0`, dark outlines, pastel fills) or its look. Borrow the interaction model only.

## Content rules

- Lessons are INDEPENDENT: each has its own problem and dataset. No shared fictional company.
- Each step has a chapter: `problem | technique | tradeoff | recap`.
- "In production" blocks describe the author's real-world experience GENERICALLY: no client names, no client data, no confidential numbers.
- Tone: direct, technical, no self-promotion. It must hold up as a LinkedIn post.
- Metrics shown in scenes are measured by the lab, never invented: tokens, TTFT / latency, cost per request, recall@k, MRR, faithfulness, parse failure rate, steps / tool calls, success rate.
- Public datasets only, with license noted in the lesson.

## v1 lesson scope

1. Structured outputs & tool calling
2. RAG: naive → hybrid (BM25 + vector, RRF) → rerank
3. Chunking and document ingestion with OCR
4. Evals: dataset, LLM-as-judge, Ragas, regression in CI
5. Observability with Langfuse (traces, cost, prompt versioning)
6. LangGraph agent (state, checkpointing, human-in-the-loop)
7. Multi-agent with supervisor + MCP
8. Production: LiteLLM gateway, fallback, cache, guardrails
9. Capstone: document Q&A assistant, end to end

## Author profile (for "In production" blocks)

Senior SWE / AI Engineer, 7+ years: LLMs, BAML, agents and tool calling, LangGraph, MCP, RAG with pgvector / hybrid search / RRF, Azure AI Search, Document Intelligence / OCR, evals, Temporal, TypeScript / Python.

## Working conventions

- Plans live in `.planning/<slug>/` (`spec.md`, `scenarios.md`, `architecture.md`, `todo.md`), per the constitution.
- Package managers: `uv` for Python, `npm` for the site (Node 22).
- Commits: atomic, imperative mood, no AI signatures.
- Secrets only in `.env` (gitignored). `.env.example` documents every variable.
