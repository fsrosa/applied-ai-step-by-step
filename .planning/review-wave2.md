# Review: lesson plans, wave 2 (2026-11-30)

Adversarial review and reconciliation of the nine lesson plans in `.planning/lesson-*/`, checked against `.planning/decisions.md` (binding, including the "Lesson-plan decisions (wave 2)" section and the provider decisions committed at 12:27 and 12:30 the same day), the contract in `contract/src/lesson_contract/`, the lab in `lab/src/lab/` and the infra in `infra/`. Claims were verified against code, not against other plans.

Outputs:
- every lesson plan edited in place, with `state: confirmed`;
- `.planning/lab-extensions/` (EXT-1 … EXT-24), which replaces every `CR-L*`, `LCR-*` and `L*` request;
- `.planning/infra-extensions/` (INF-1 … INF-10).

No code was edited and nothing was committed.

## 1. Top risks, ranked by cost of being wrong

1. **No live call works today: OpenCode Go requires `x-opencode-session`.** Decisions moved the provider to OpenCode Go, and the infra README records that Go answers HTTP 400 `MissingSessionID` without the header. The lab's `LiteLLMGateway` sends no such header. Fix: EXT-24, blocking for every lesson and first in Wave A. It also adds a clean stop on allowance exhaustion and a refusal to start inside Go's 2× billing windows, which would otherwise double cost chips depending on the hour.
2. **The Go switch is uncommitted.** `infra/litellm/config.yaml`, `infra/README.md`, `.env.example`, `lab/config/pricing.toml` (`2026-11-30-go`), `lab/config/models.toml` and two test files are modified in the working tree; `decisions.md` already records the switch. The plans now assume it. If that work is discarded, every price, the embed model and EXT-24 are wrong. The infra todo now starts with "commit the Go switch on its own".
3. **Lesson 1 no longer fits the cap at n = 120.** With Go list prices (no promotion), the estimate is $0.37, or $0.55 × 1.5. Fixed: n = 100 (50 + 50), $0.30, or $0.46 × 1.5.
4. **Lesson 8's backup changed twice.** The task said `glm-5.3-flash`. The later decision (12:30) replaces it with `google/gemini-3.1-flash-lite` via OpenRouter. The plan now follows the later decision. This makes the live run depend on `OPENROUTER_API_KEY`, which the user has not provided yet. It also makes the backup pricier again (2.4× per request). Claim C4 stays removed per decisions, and step 3 quotes both costs without a verb. Infra INF-10 adds the provider. Lab EXT-1 must probe reasoning on the backup too.
5. **Lesson 6 cannot pass the pre-run guard without EXT-10.** Uncached, the estimate is $0.73 × 1.5 = $1.09. With cached-prompt estimates it is $0.30. Its token projection, ≈ 4.6M × 1.5 ≈ 6.9M, also exceeds `max_tokens` = 5M, so the run sets `LAB_MAX_TOKENS=8000000` (the override exists via the pydantic env field). Lesson 7 now needs EXT-10 or n = 20 (uncached $0.57 × 1.5).
6. **Retrieval metrics would be silently truncated.** `PgVectorStore` always builds HNSW, and with `ef_search = 40` a top-50 or top-100 returns at most 40 rows (`adapters/pgvector_store.py`). Fix: EXT-13 `exact=True` in lessons 2, 3 and 9.
7. **Prepared artifacts depended on the selection.** `ArtifactCache` is keyed by lesson, `prepare_version` and revision, not by selection. Lessons 1, 2, 3 and 9 built pools or corpora from the selected samples, so `--sample 5` would poison the full run's artifact. Fix: EXT-8 `pctx.files` and a written rule. Lesson 9 now ingests all 62 papers, and lesson 2 builds its corpus from all test questions.
8. **Judge time inside latency chips.** `excluded_ms` covers only rate-limit waits and retries. Ragas judges in lessons 2 and 9 ran inside `run`, so their time counted. Fix: EXT-12 `ctx.unmeasured()`.
9. **Docling cannot run during `prepare`.** Decisions let `make ocr-up` stop TEI, and lesson 9's `prepare` needs TEI for calibration. Fix: EXT-14's `lab convert` (cached, run under `ocr-up`), and every live procedure reads `ocr-up → lab convert → ocr-down → lab run`.
10. **TEI refuses deep rerank requests.** `tei-rerank` runs with `--max-client-batch-size 64`, which refuses lesson 2's 100-document request. Long abstract-plus-question pairs exceed 512 tokens. Fix: INF-2 raises the limit to 128 and adds `--auto-truncate`.
11. **The judge burns Go allowance 4× faster than its list cost.** The infra README measured `allowance / list_cost` = 4.0 for `gpt-6-luna` (0.6 for DeepSeek). Lessons 2, 4 and 9 are judge-heavy. Cost chips stay at list price, but runs must be paced across the 5-hour window. EXT-24 stops cleanly and `lab doctor` shows the remaining window.
12. **Storyboard defects found and fixed:**
    - lesson 9 sublabels over 32 characters;
    - lesson 9 typed span count ("6 spans") and placeholder change texts (`{a}`, `{b}`);
    - lesson 9 badge "answers 100% unanswerable", 25 characters;
    - lesson 8 typed numbers in change texts, an oversized grid (7×4 → 6×3), a stale `ChatError` snippet and the `l8-` cache namespace;
    - lesson 4 geometry (the humans entity exits at step 5; links per step range);
    - `--variants`, which does not exist (`--variant` is repeatable), in lessons 4, 6, 7 and 8.
13. **Metric ids that do not exist in `metric_defs`:**
    - `mrr_at_10` → `mrr`;
    - `tokens_per_task` → `tokens_per_request`;
    - `llm_calls_per_task` → `llm_calls_per_request`.

    The "/ task" labels are kept, and the claims are rewritten as `variant.metric`.

Minor:
- `lessons/catalog.json` orders tracks differently from the lesson numbering in decisions (L2 = rag, L3 = chunking, L4 = evals, L5 = observability). Titles match the catalog exactly.
- All dataset licences were re-checked as recorded in each spec. Every dataset is independent of the others; no two lessons share a dataset or a corpus.

## 2. Budget (OpenCode Go list prices `2026-11-30-go`; OpenRouter list for the Gemini backup)

| Lesson | n | Estimate | × 1.5 | Notes |
|---|---|---|---|---|
| L1 structured-outputs-tool-calling | 100 | $0.30 | $0.46 | was n = 120 ($0.55 × 1.5, over the cap) |
| L2 rag-hybrid-rerank | 60 | $0.26 | $0.40 | judge ≈ 70% of spend; grow to 80 only if the probe halves the judge cost |
| L3 chunking-ocr-ingestion | all | ≤ $0.04 | ≤ $0.06 | embeddings only; ≈ 90 min of CPU for Docling |
| L4 evals-llm-judge-ci | 83 | $0.21 | $0.31 | judge ≈ 75% |
| L5 observability-langfuse | 200 | $0.22 | $0.34 | fallback n = 150 |
| L6 langgraph-agent-hitl | 12 | $0.20 (cached) | $0.30 | EXT-10 blocking; `LAB_MAX_TOKENS=8000000` |
| L7 multi-agent-supervisor-mcp | 24 | $0.13 (cached) | $0.20 | without EXT-10, n = 20 ($0.47 × 1.5) |
| L8 production-gateway | 60 + 156 | $0.10 | $0.15 | Gemini backup at OpenRouter list |
| L9 capstone-document-qa | 80 | $0.29 | $0.44 | fallback n = 60 |
| **Total** | | **≈ $1.75** | **≈ $2.66** | under the US$ 5 total; dev smoke runs come out of the remainder |

All lessons are at or under US$ 0.50 after the 1.5 factor. Runs inside Go's 2× windows (weekdays 01–04 and 06–10 UTC) would double DeepSeek costs, which is why EXT-24 refuses to start there.

## 3. What changed, per lesson

- **L1:**
  - n = 100;
  - Go prices;
  - `qwen3-embedding-8b`;
  - the tool pool comes from the full pinned files (EXT-8);
  - CR-L1 rejected and CR-L3 no change;
  - EXT-24 and EXT-1 blocking.
- **L2:**
  - `mrr`;
  - exact search (EXT-13);
  - `keyword_index(k1=1.2, b=0.75, tokenizer=bm25_tokens)` (EXT-18);
  - judge in `ctx.unmeasured()`;
  - Ragas `FactualCorrectness` if `AnswerCorrectness` is legacy;
  - INF-2;
  - corpus from all test questions;
  - Go prices;
  - `qwen3-embedding-8b` without a query instruction (stated in provenance).
- **L3:**
  - extra scanned pages per decisions, by a pinned, re-derivable rule;
  - `lab convert` with per-variant `ConvertOptions` (single-page OCR via `page_range`);
  - one lesson-level `prepare` builds every index;
  - ingest facts travel in variant outputs (CR-L1 rejected);
  - RapidOCR;
  - pre-flight P4.
- **L4:**
  - geometry fix;
  - temperature 0 for the A/A run;
  - label cut disclosed;
  - G-Eval without logprobs;
  - cassettes allowed;
  - DeepEval adapter lesson-local;
  - Go prices.
- **L5:**
  - tracing policy off / on / sampled (EXT-15, OTel TraceIdRatio on the low 64 bits);
  - `ctx.stage` spans (EXT-11);
  - `ctx.chat(prompt=PromptRef)` (EXT-17);
  - v2 observations read-back (EXT-16);
  - spike outcome resolved as native, or `LAB_TRACING_GENERATIONS=lab` plus INF-7;
  - Go prices.
- **L6:**
  - EXT-10 blocking;
  - `LAB_MAX_TOKENS`;
  - Postgres checkpointer through `pctx.postgres_url` and `lifespan` (EXT-7);
  - `HttpFiles` raw-URL fetch (LCR-10 rejected);
  - metric renames;
  - Go prices;
  - one Go session per task.
- **L7:**
  - `supervisor_large` and the kimi row removed (decisions: `chat-large` unused unless the small model fails);
  - `llm_calls_per_request` / `tokens_per_request`;
  - `tool_ms_p50` via `stage_latency_p("tool", 50, pooled=True)`;
  - handoff tools use `lab_stage="handoff"`;
  - Go prices and the n = 20 fallback.
- **L8:**
  - backup `google/gemini-3.1-flash-lite` via OpenRouter;
  - C4 removed;
  - the §7.3 reasoning gate removed in favour of INF-1 / EXT-1;
  - traffic 60 requests over 30 prompts;
  - two invocations, traffic at `--concurrency 1` (LCR-7 rejected);
  - `GatewayExpectations` (EXT-3), `ctx.try_chat` (EXT-4), `proxy=` (EXT-2), strata and per-stratum sizes (EXT-5);
  - `hang-stub` as the default slow target (INF-5);
  - the canary is only hashed into params, so it never reaches results;
  - `lab-change-requests.md` reduced to an LCR → EXT pointer table.
- **L9:**
  - all 62 papers ingested regardless of selection;
  - arXiv PDFs as a second dataset with polite fetch (EXT-5);
  - calibration through `pctx.files` and `pctx.reranker` (EXT-8);
  - `lab convert` (EXT-14);
  - exact filtered search;
  - judge in `ctx.unmeasured()`;
  - τ and coverage read from records;
  - sublabels shortened;
  - `ctx.chat(..., response_format=CITED_ANSWER_FORMAT)`;
  - prevalence sentence in step 2 (decisions);
  - Q1–Q6 resolved.

## 4. Extensions

Lab (`.planning/lab-extensions/spec.md`), blocking lessons in brackets:
- EXT-1 reasoning probe [1–9];
- EXT-2 proxy params [8];
- EXT-3 gateway expectations [8];
- EXT-4 `try_chat` [8];
- EXT-5 composite datasets and polite fetch [8, 9];
- EXT-6 slices [7];
- EXT-7 lifespan [6, 7];
- EXT-8 `PrepareContext` additions [1, 2, 3, 6, 9];
- EXT-9 prepare estimate [—];
- EXT-10 cached estimates [6];
- EXT-11 `ctx.stage` [2, 5, 7];
- EXT-12 `ctx.unmeasured` [2, 9];
- EXT-13 exact search [2, 3, 9];
- EXT-14 conversion and `lab convert` [3, 9];
- EXT-15 tracing policy [5];
- EXT-16 enrichment and `TraceReader` [5];
- EXT-17 `PromptRegistry` [5];
- EXT-18 retrieval derivers [—];
- EXT-19 prose helpers [—];
- EXT-20 source digests [—];
- EXT-21 extras [2–9];
- EXT-22 Ragas embeddings [conditional];
- EXT-23 non-streaming [contingency];
- EXT-24 Go session header, quota stop and 2× windows [1–9].

Rejected requests and their reasons are in lab-extensions §2.1.

Infra (`.planning/infra-extensions/spec.md`):
- INF-1 reasoning off per deployment (done in the working tree for OpenCode);
- INF-2 TEI limits;
- INF-3 Docling profile `ocr`;
- INF-4 `demo-slow-primary`;
- INF-5 hang stub;
- INF-6 cooldowns and guardrails;
- INF-7 no-callback config (conditional);
- INF-8 smoke checks;
- INF-9 rejected requests;
- INF-10 OpenRouter provider and the Gemini backup / `chat-alt`.

## 5. Questions only the user can answer

1. **Commit the OpenCode Go working-tree changes?** The plans assume them, as decisions now do.
2. **`OPENROUTER_API_KEY`** is needed before lesson 8's fallback steps can run live. Also needed: the BYOK provider slug for the `only` pin.
3. **Lesson 8 and C4:** decisions dropped the "backup is pricier" angle when the backup was `glm-5.3-flash`. With Gemini the measured cost does rise (≈ 2.4× per request). Keep the neutral wording, or restore C4 as a claim?
4. **Docker Desktop ≥ 10 GiB** (user action, decisions) before lessons 3 and 9.
5. **The lesson 5 spike outcome** (native prompt link versus app-created generations) decides whether INF-7 is built.
6. **Go allowance:** the monthly allowance in dollars is not recorded anywhere. With the judge drawing 4× allowance per list dollar, lessons 2, 4 and 9 may each need their own 5-hour window. A short note in decisions would let `lab estimate` warn about it.
