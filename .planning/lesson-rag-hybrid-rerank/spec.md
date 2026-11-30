---
state: confirmed
complexity: medium
ticket: N/A
branch: main
lesson_id: rag-hybrid-rerank
---

# Specification: Lesson `rag-hybrid-rerank` — RAG: naive to hybrid to rerank

Inputs this plan conforms to: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding), `.planning/lesson-contract/spec.md` (confirmed; implemented in `contract/src/lesson_contract/`), `.planning/lab/spec.md` (lab framework, draft), `.planning/infra/spec.md` (draft). Where the lab or infra plans still say `text-embedding-3-small` / 1536 dims, `decisions.md` wins: **`embed` = `qwen3-embedding-8b` with `dimensions: 1024`**, served by OpenCode Go.

## 1. Summary & Goals

**Problem.** A question-answering assistant over biomedical literature (PubMed abstracts) answers from the 5 abstracts that a pure vector search returns. Biomedical questions are full of rare exact identifiers (gene symbols, drug names, acronyms such as *STAG2*, *Neu5Gc*, *ibalizumab*, *IL-6*), which dense embeddings blur. The lesson measures, step by step, what each retrieval layer buys and costs:

1. naive vector retrieval (problem),
2. where it fails: rare-term questions (problem, same measurement sliced),
3. BM25 alone (technique, retrieval-only),
4. hybrid BM25 + vector fused with Reciprocal Rank Fusion (technique, retrieval-only),
5. cross-encoder rerank on top of the fusion (technique, full RAG),
6. rerank depth 100 vs 30: latency vs recall (tradeoff, retrieval-only),
7. recap.

Goals:
- Every number is measured by the lab on a fixed, public, licensed sample (BioASQ via `enelpol/rag-mini-bioasq`).
- Retrieval quality (recall@10, MRR@10), answer quality (Ragas faithfulness, Ragas answer correctness), latency (retrieval p50, end-to-end p50) and cost per 1k questions, all from the same questions.
- Fits the **US$ 0.50 per-lesson cap** including corpus embeddings and Ragas judge calls (§6).
- Independent from the other lessons: own problem (biomedical QA), own dataset (BioASQ), no shared fictional company.

Non-goals: Postgres FTS / ParadeDB BM25 (decisions: BM25 in-process), HNSW tuning (exact search here; HNSW only mentioned "in production"), query rewriting / HyDE, chunking (lesson `chunking-ocr-ingestion`), abstention and citations (capstone).

## 2. Dataset

| Field | Value |
|---|---|
| Name (provenance) | `BioASQ Task 11b (rag-mini-bioasq subset)` |
| URL | https://huggingface.co/datasets/enelpol/rag-mini-bioasq |
| License | **CC-BY-2.5** (HF card metadata `license: cc-by-2.5`, verified 2026-11-30 via `https://huggingface.co/api/datasets/enelpol/rag-mini-bioasq`; matches BioASQ's distribution licence for its training data). Not gated. |
| Upstream | Derived from `rag-datasets/rag-mini-bioasq` (also CC-BY-2.5), itself generated from BioASQ Task 11b training data (http://participants-area.bioasq.org/Tasks/11b/trainingDataset/). Passages are PubMed abstracts keyed by PMID. |
| Revision pin | `8a845907dc1cff31d42fa6f7bb9c6eef5f3ae6f6` |
| Files (sha256 measured 2026-11-30) | `question-answer-passages/test-00000-of-00001.parquet` (`af1e6bb5e191821e7edfed4118658551612c33759ee25fb601647cda0e0ff602`, 707 rows: `question, answer, id, relevant_passage_ids`); `text-corpus/test-00000-of-00001.parquet` (`8ac2d54f2fe5de176f452eb88987b0452c79b60b818769dab2c38f313f72d211`, 40,181 rows: `passage, id`). |
| `redistributable` | `True` (CC BY 2.5 with attribution) → tiny fixture subset (10 questions + their passages) committed under `lab/tests/fixtures/datasets/rag-hybrid-rerank/` with `ATTRIBUTION.md`. |

Measured facts (2026-11-30, local inspection of the pinned files):
- All 6,081 distinct `relevant_passage_ids` of the 707 test questions exist in the corpus.
- Relevant passages per question: mean 8.7, median 6, max 77 → recall is **capped** at k (BEIR-style `R_cap@k`).
- Corpus passages: mean 1,484 characters (≈ 370–450 tokens); 1 passage under 20 characters (dropped by the loader, pure filter).
- Reference answers (BioASQ "ideal answers"): mean 237 characters. Questions: mean 8.5 words.

**Subset (what the lab indexes and asks):**
- **Corpus = the 6,081 passages judged relevant to any of the 707 test questions.** Deterministic, no random sampling. The 600+ questions not in the measured sample contribute their relevant abstracts as topical distractors (same domain, same writing style), which keeps the corpus realistic while embedding ≈ 15% of the full 40k (cost, §6). Stated in `DatasetInfo.subset` and provenance notes.
- **Questions:** seeded prefix sample of the 707 test questions, `default_sample = 60` (§6 explains the number; growing `n` reuses cached samples). `stratify = False` (the subset has no question-type field).
- `DatasetInfo(name="BioASQ Task 11b (rag-mini-bioasq subset)", url=…, license="CC-BY-2.5", revision="8a845907…", subset="test questions; corpus = 6,081 abstracts relevant to any test question", redistributable=True)`.

Sample record (`dataset.py`, frozen Pydantic): `BioAsqSample(id: str (BioASQ id), stratum: "", question: str, reference_answer: str, relevant_ids: frozenset[int])`. Corpus record: `Passage(pmid: int, text: str)`.

## 3. Variants (one per measured step)

All variants share: question → retrieval → (optional) generation. Roles map to aliases via `lab/config/models.toml` (never hard-coded): `generator → chat-small` (`deepseek-v4.1-flash`), `embedder → embed` (`qwen3-embedding-8b`, 1024 d), `reranker → rerank` (TEI CPU `BAAI/bge-reranker-base`), `judge → judge` (`gpt-6-luna`).

| Variant id | Step(s) | Retrieval | Generation + judge | Roles used |
|---|---|---|---|---|
| `vector_only` | `naive-vector`, `lexical-gap` | embed question → pgvector exact cosine top-10 | top-5 → generator; Ragas faithfulness + answer correctness | embedder, generator, judge |
| `bm25_only` | `bm25` | in-process BM25 (Okapi, `k1=1.2, b=0.75`) top-10 | none (retrieval-only) | — (no model calls) |
| `hybrid_rrf` | `hybrid-rrf` | vector top-50 ∥ BM25 top-50 (concurrent) → RRF (`k=60`) → top-10 | none (retrieval-only) | embedder |
| `hybrid_rerank` | `rerank`, `recap` | RRF top-30 → cross-encoder rerank → top-10 | top-5 → generator; Ragas faithfulness + answer correctness | embedder, reranker, generator, judge |
| `rerank_depth_100` | `rerank-depth` | RRF top-100 → cross-encoder rerank → top-10 | none (retrieval-only) | embedder, reranker |

Variant params (part of the config hash): `k_retrieve=10`, `k_context=5`, `candidates` (50 per leg for RRF; 30/100 for rerank), `rrf_k=60`, `bm25={k1, b, tokenizer_version}`, `prompt_version`, `max_tokens=300`, `temperature=0`.

Why two generation variants only: Ragas judge calls dominate cost (§6). BM25, fusion and depth are retrieval changes; their effect is measured with recall/MRR/retrieval latency on the same questions. Generation metrics are measured at the start (naive) and on the final pipeline (rerank), and the narrative compares those two. Retrieval-only steps show `—` for faithfulness, answer correctness, end-to-end latency and cost (contract `null`), with the reason stated in each metric's description.

**Generation prompt** (`prompts.py`, versioned): system: "Answer the biomedical question using only the numbered abstracts. Answer in at most 3 sentences. If the abstracts do not contain the answer, say so." User: question + abstracts as `[1] <text>` … `[5] <text>`. Same prompt for both generation variants so only retrieval changes.

**Judge**: Ragas, pinned to the current release in `uv.lock` (decisions), with `LangchainLLMWrapper(ctx.chat_model("judge"))`. Metrics: `Faithfulness` (claims in the answer supported by the 5 contexts) and the release's current answer metric (decisions): `FactualCorrectness(mode="f1")` if `AnswerCorrectness` is legacy in the pinned release, else `AnswerCorrectness` (factual overlap + semantic similarity, weights `[0.75, 0.25]`, embeddings through `GatewayEmbeddings`, EXT-22). The chip id and label stay `answer_correctness` / "Answer correctness". The tooltip names the Ragas metric actually used, read from the pinned version at build time. The judge runs at the end of `run` inside `ctx.unmeasured()` (EXT-12), so its time never enters `wall_ms` and its spend is ledgered as `judge`.

## 4. Metrics (`MetricDef`, declared order = chip order)

| id | label | format / precision / unit | better | description (tooltip, final text) | per-sample computation |
|---|---|---|---|---|---|
| `recall_at_10` | `Recall@10` | percent / 0 / null | up | "Share of a question's relevant abstracts found in the top 10 results, capped at 10 (BioASQ judgments). Mean over questions." | `|top10 ∩ relevant| / min(|relevant|, 10)` (pure `retrieval_metrics.recall_at_k` with cap) |
| `mrr` | `MRR@10` | decimal / 2 / null | up | "Mean reciprocal rank of the first relevant abstract in the top 10 (0 when none)." | `1/rank` of first relevant in top 10, else 0 |
| `faithfulness` | `Faithfulness` | percent / 0 / null | up | "Ragas faithfulness: share of claims in the answer supported by the 5 abstracts sent to the model, judged by an LLM from a different model family. Measured only on steps that generate answers." | Ragas score ∈ [0,1]; `None` if the judge call failed (excluded, counted in diagnostics) |
| `answer_correctness` | `Answer correctness` | percent / 0 / null | up | "Ragas answer correctness against the BioASQ reference answer (the tooltip names the pinned Ragas metric). Measured only on steps that generate answers." | Ragas score ∈ [0,1] (lesson-local `MetricDef`) |
| `retrieval_p50_ms` | `Retrieval p50` | duration_ms / 0 / null | down | "Median time from question to final top-10 list: query embedding, vector and BM25 search, fusion and rerank, as applicable." | stage `retrieval` (`ctx.stage`, EXT-11), p50 type-7 over ok samples |
| `latency_p50_ms` | `Latency p50` | duration_ms / 0 / null | down | "Median end-to-end time from question to answer (retrieval + generation). Excludes evaluation. Measured only on steps that generate answers." | `wall_ms` (judge time excluded by `ctx.unmeasured()`, EXT-12) |
| `cost_per_1k_usd` | `Cost / 1k questions` | usd / 2 / null | down | "Model cost for 1,000 questions at the gateway's prices: query embedding, rerank and generation. Excludes indexing and evaluation. Measured only on steps that generate answers." | `cost_per_1k(roles=("generator","embedder","reranker"))` |

Aggregators (`metrics.py`): `MetricDef`s from `lab.domain.metric_defs` (`recall_at_k(10)`, `mrr(label="MRR@10")`) with lesson descriptions; aggregators `mean_score("recall_at_10")`, `mean_score("mrr")`, `mean_score("faithfulness")`, `mean_score("answer_correctness")`, `stage_latency_p("retrieval", 50)` (EXT-11), `latency_p(50)`, `cost_per_1k(...)`. The canonical id is `mrr`; the cut-off at 10 is in the label and description. The three generation-dependent aggregators are wrapped by a lesson-local pure `only_if_generated(agg)` that returns `None` when no sample of the variant has a `generator` call, so `null` on retrieval-only steps is produced by measurement, not by authoring.

**Slice diagnostics (prose only, not chips):** per-sample score `has_rare_term: bool` (pure deriver, §8 L1) → slice means of `recall_at_10` per variant for rare / non-rare questions, and the share of rare-term questions. Computed by `slices.py` (pure) from `VariantResult.records` in `build_lesson`, and interpolated with `lesson_contract.authoring.format_value` and the `recall_at_10` `MetricDef` (no new helper: CR-L9 rejected).

## 5. Claims (export fails if any does not hold — lab E6)

| id | Statement used in prose | `holds(results)` |
|---|---|---|
| C1 | "Vector recall is lower on rare-term questions" (step 2) | `slice(vector_only, rare).recall < slice(vector_only, non_rare).recall` |
| C2 | "BM25 beats vectors on rare-term questions" (step 3) | `slice(bm25_only, rare).recall > slice(vector_only, rare).recall` |
| C3 | "Hybrid RRF beats vector-only recall" (step 4) | `hybrid_rrf.recall_at_10 > vector_only.recall_at_10` |
| C4 | "BM25 retrieval is faster than vector retrieval (no embedding call)" (step 3) | `bm25_only.retrieval_p50_ms < vector_only.retrieval_p50_ms` |
| C5 | "Rerank improves MRR over fusion" (step 5) | `hybrid_rerank.mrr > hybrid_rrf.mrr` |
| C6 | "Rerank adds retrieval latency" (step 5) | `hybrid_rerank.retrieval_p50_ms > hybrid_rrf.retrieval_p50_ms` |
| C7 | "The final pipeline answers more correctly than naive" (steps 5, 7) | `hybrid_rerank.answer_correctness > vector_only.answer_correctness` |
| C8 | "Depth 100 costs far more latency than it adds recall" (step 6) | `rerank_depth_100.retrieval_p50_ms ≥ 1.5 × hybrid_rerank.retrieval_p50_ms` and `rerank_depth_100.recall_at_10 − hybrid_rerank.recall_at_10 < 0.05` |

Rule for prose: when `lab report` flags overlapping CIs for a compared pair (`overlapping_steps`), the sentence uses `differs` (EXT-19) and says "moved from X to Y" without "improves"/"drops", and the related claim is removed. Faithfulness is reported, not claimed (no hypothesis direction is asserted for it).

## 6. Cost estimate (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models` on 2026-11-30, `pricing.toml` version `2026-11-30-go`)

Prices per 1M tokens: `deepseek-v4.1-flash` input **$0.15** / output **$0.60** / cached read $0.003. `gpt-6-luna` (≤ 272K context) input **$0.10** / output **$0.50** / cached read $0.01. `qwen3-embedding-8b` **$0.01** input. TEI rerank: $0 (self-hosted CPU). Costs are at Go list prices (decisions: "Cost metric"), and runs avoid Go's 2× windows (weekdays 01–04 and 06–10 UTC).

Token assumptions (tiktoken estimates; replaced by provider `usage` after the probe): abstract ≈ 450 tokens (the Qwen3 tokenizer on biomedical text runs ≈ 1.2× tiktoken; replaced by measured `usage` after the probe); generation call ≈ 2,525 input (5 × 450 + 250 instructions + 25 question), ≈ 120 output (cap 300). Ragas per answered question ≈ 8,650 input / 1,300 output (faithfulness: statement extraction + NLI over 2,250 context tokens; answer correctness: statement extraction ×2 + classification; prompts include few-shot examples) + ≈ 300 embedding tokens.

| Item | Tokens | Cost |
|---|---|---|---|
| Index corpus (once, `prepare`): 6,081 × 450 | 2.74 M embed | $0.027 |
| Query embeddings: 60 × 4 vector variants × 25 | 6 k embed | < $0.001 |
| Generation: 2 variants × 60 = 120 calls | 303 k in / 14 k out | $0.054 |
| Ragas judge: 120 answers | 1.04 M in / 156 k out (+36 k embed) | $0.182 |
| Warmup (2 calls/alias) | ~2 k | < $0.001 |
| **Total** | | **≈ $0.26** |
| With lab `safety_factor = 1.5` (pre-run guard) | | ≈ $0.40 ✓ |

The corpus embedding runs in `prepare`. It is metered live but was not in the lab's pre-run estimate; `prepare_estimate` (EXT-9) adds it as its own line. It is spent once per `prepare_version`, and the cached vectors are reused by later runs.

Why `n = 60`: at `n = 80` the total is ≈ $0.35 (≈ $0.52 with the safety factor, over the cap). Retrieval CIs at n=60 are ±≈8 pp per variant. All variants run the same questions, and the per-variant intervals that `overlapping_steps` compares are conservative for paired data (CR-L11 rejected). **Probe plan:** `lab run rag-hybrid-rerank --sample 5`, then `lab report`; if the measured per-answer judge cost is ≤ 50% of the estimate, grow to `--sample 80` (the prefix property reuses the first 60; `lab estimate` must still show ≤ $0.50 × 1.5). Retrieval-only variants cost < $0.001 at any n.

Rerank and retrieval-only variants add no API cost. Total lesson budget share: ≈ 5–7% of the US$ 5 cap.

## 7. Resources

- **pgvector** (`lab-postgres`, `PGVECTOR_URL`): table `lab_rag_hybrid_rerank_passages` (`id bigint primary key` = PMID, `text text`, `embedding vector(1024)`), created by `pctx.vector_store("passages", 1024, exact=True)` (EXT-13). **Exact cosine scan, no ANN index**. The default HNSW index with `ef_search = 40` would silently return ≤ 40 rows for the 50-per-leg and 100-candidate queries. 6,081 rows scan in a few ms and exact search keeps vector results deterministic, so step deltas are not polluted by HNSW recall noise. Query: `ORDER BY embedding <=> $1 LIMIT k`.
- **BM25**: `Bm25Index` (`rank_bm25.BM25Okapi`) built in `prepare` with `pctx.keyword_index(k1=1.2, b=0.75, tokenizer=bm25_tokens)` over the same 6,081 passages, with the shared tokenizer (`lab/src/lab/retrieval/tokenize.py`, EXT-18; the index's default tokenizer would split `IL-6`): lowercase, split on whitespace and punctuation except intra-token `-` and digits (`IL-6`, `H3K27` stay whole), English stopword list, no stemming. In-process, no network (decisions.md).
- **Reranker**: TEI CPU `BAAI/bge-reranker-base` via LiteLLM `rerank` alias (fallback `TEI_RERANK_URL`), max 512 tokens per pair. **Infra INF-2:** `tei-rerank` runs with `--max-client-batch-size 64` today (`infra/compose.yaml`), and a request with more inputs is refused. `rerank_depth_100` sends 100 documents in one request, so INF-2 raises the limit to 128 and adds `--auto-truncate`: an abstract of ~450 tokens plus the question can exceed 512, which would otherwise return a 4xx and crash the sample. Compute batching stays bounded by `--max-batch-tokens 2048`.
- **Embeddings**: `embed` alias (`qwen3-embedding-8b` with `dimensions: 1024`, decisions) via LiteLLM, batches of 64 in `prepare`. Queries and passages are embedded as plain text, without Qwen3's optional query instruction; `provenance.notes` says so.
- **Artifacts** (`lab/.cache/artifacts/rag-hybrid-rerank/<prepare_version>-<revision>/`): corpus embeddings (npy), BM25 tokenized corpus, document-frequency table used by `has_rare_term`.
- No OCR, no new containers (TEI already in infra).

## 8. Layered Architecture Plan (Inside-Out)

Paths relative to repo root; `P/` = `lab/src/lab/lessons/rag_hybrid_rerank/`, `R/` = `lab/src/lab/retrieval/` (shared, EXT-18).

- **Layer 1: Derivers (pure)**
  - `R/fusion.py`: `rrf(rankings: Sequence[Sequence[str]], k: int = 60, top_n: int) -> list[tuple[str, float]]` (ties broken by best single rank, then id).
  - `R/tokenize.py`: `bm25_tokens(text) -> list[str]` (rules in §7), `STOPWORDS`.
  - `P/text.py`: `document_frequencies(token_lists) -> dict[str,int]`; `rare_terms(question, df, max_df=3) -> list[str]` (token with corpus df ≤ 3 **and** shape of an identifier: contains a digit, or ≥ 2 uppercase letters, or a hyphen between alphanumerics); `has_rare_term(...) -> bool`.
  - `P/dataset.py` (parsing part): `parse_questions(rows) -> list[BioAsqSample]`, `build_corpus(passages, questions) -> list[Passage]` (union of relevant ids over **all** test questions in the pinned file, read in `prepare` through `pctx.files` (EXT-8), never over the selection; drop < 20 chars, sorted by PMID).
  - `P/prompts.py`: `render_messages(question, passages) -> tuple[Message, ...]`, `PROMPT_VERSION`.
  - `P/scoring.py`: `score(sample, output) -> Scores` = `{recall_at_10, mrr, has_rare_term, faithfulness, answer_correctness}` (judge scores copied from `output.eval`, which the variant fills inside `ctx.unmeasured()`).
  - `P/slices.py`: `slice_mean(records, score_key, where) -> float | None`, `rare_share(records)`.
  - `P/metrics.py`: `METRICS: list[MetricSpec]`, `only_if_generated`.
  - `P/scenes.py`: one pure function per step returning `Scene` (uses `lesson_contract.authoring`), parameterised by measured values for badges/payloads.
  - `P/narrative.py`: `build_lesson(results) -> Lesson`, `CLAIMS`.
- **Layer 2: Orchestration**
  - `P/variants.py`: the 5 `FnVariant`s (`run(sample, ctx, resources)`; retrieval inside `async with ctx.stage("retrieval")` (EXT-11); vector and BM25 legs concurrent via `asyncio.gather`; generation via `ctx.chat("generator", ...)`; then `async with ctx.unmeasured(): eval = await judge(...)` (EXT-12)). Output model `RagOutput(retrieved: list[int], context_ids: list[int], answer: str | None, eval: dict[str, float | None])`.
  - `P/judge.py`: `judge(sample, answer, contexts, ctx) -> dict[str, float | None]` running Ragas `Faithfulness` and the pinned answer metric through the judge role; skipped when `answer is None`.
  - `P/__init__.py`: `LESSON = LessonModule(id="rag-hybrid-rerank", roles={"generator","embedder","reranker","judge"}, dataset=SOURCE, default_sample=60, sample_seed=20261130, stratify=False, variants=…, score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, prepare_version="1")`.
  - `P/prepare.py`: `prepare(pctx, samples) -> RagResources` (embed + upsert corpus once, build BM25, df table; artifact-cached).
- **Layer 3: Adapters** (framework-owned; this lesson only configures): `PgVectorStore`, `Bm25Index`, `GatewayEmbedder`, `GatewayReranker`/`TeiReranker`, `HuggingFaceFiles`, `LiteLLMGateway`, `GatewayChatModel`, and `GatewayEmbeddings` only if the pinned answer metric needs embeddings (EXT-22).
- **Layer 4: Entrypoints**: registry entry in `lab/src/lab/lessons/__init__.py`; CLI unchanged (`lab run|report|export rag-hybrid-rerank`).

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/rag_hybrid_rerank/{__init__,dataset,text,prompts,prepare,variants,judge,scoring,slices,metrics,scenes,narrative}.py`; (`lab/src/lab/retrieval/{fusion,tokenize}.py` come from EXT-18); `lab/tests/lessons/rag_hybrid_rerank/{test_fusion,test_tokenize,test_text,test_scoring,test_slices,test_build_lesson,test_replay}.py`; fixtures `lab/tests/fixtures/datasets/rag-hybrid-rerank/{questions.parquet,passages.parquet,ATTRIBUTION.md}`, `lab/tests/fixtures/results/rag-hybrid-rerank/*.jsonl`, `lab/tests/fixtures/cassettes/rag-hybrid-rerank/` (≤ 5 samples per variant, decisions.md).
- **Modify:** `lab/src/lab/lessons/__init__.py` (register), `lab/datasets.lock.toml` (via `lab datasets lock`), `lab/config/models.toml` (no per-lesson override needed), `lessons/rag-hybrid-rerank.json` (via `lab export` only), `lessons/catalog.json` (via `lab publish` only).
- **Infra (owned by `.planning/infra-extensions/`):** INF-2 `tei-rerank` `--max-client-batch-size 128` and `--auto-truncate`.

## 10. Testing & Verification Strategy

- **Unit (Layer 1, business language):** `test_rrf_ranks_a_document_found_by_both_retrievers_above_one_found_by_either_alone`; `test_rrf_is_stable_for_ties`; `test_bm25_tokens_keep_gene_symbols_and_interleukins_whole` (`IL-6`, `H3K27me3`, `Neu5Gc`); `test_rare_term_detection_ignores_common_words_with_low_df`; `test_recall_is_capped_at_k_when_a_question_has_more_relevant_abstracts_than_slots`; `test_mrr_is_zero_when_nothing_relevant_is_retrieved`; `test_corpus_is_the_union_of_relevant_passages_minus_empty_ones`; `test_generation_metrics_are_null_for_retrieval_only_variants`; scoring against real fixture rows.
- **Lesson tests:** `build_lesson(recorded results fixture)` validates against the contract (all rules incl. L4, L5, L9, L10, L15, L21, L22); claims hold on the fixture; `lab run rag-hybrid-rerank --offline --sample 5` replays cassettes; every badge/payload number equals a `results` value (no literals: a test greps the built lesson's numbers back to `results`).
- **Integration:** `prepare` against a local pgvector (`pg` marker, skipped in CI) with `HashEmbedder`, asserting that 50- and 100-row queries return 50 and 100 rows (EXT-13); `test_judge_time_is_not_in_latency` on a fake judge with a scripted delay (EXT-12).
- **Live (manual, budgeted):** `lab doctor` → `lab run … --sample 5` → `lab report` (cost per answer) → decide n → full run → `lab report` (CIs, flagged pairs) → `lab export` → `make contract-check`.
- **Realistic seed data:** the committed 10-question BioASQ subset (with real relevant PMIDs and abstracts) and recorded SampleRecords from the probe run.

## 11. Change Requests

**Lab framework** (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-24 (OpenCode Go session header and quota stop; every live lesson);
  - EXT-1 reasoning off;
  - EXT-11 `ctx.stage` and `stage_latency_p` (was CR-L2);
  - EXT-12 `ctx.unmeasured()` for the judge (was CR-L3);
  - EXT-13 exact vector search (was CR-L7).
- **Non-blocking:**
  - EXT-8 `pctx.files` for the full corpus;
  - EXT-9 prepare estimate;
  - EXT-18 shared retrieval derivers and `keyword_index(k1, b, tokenizer)` (was CR-L5);
  - EXT-19 `differs`;
  - EXT-21 core `pyarrow`, `eval` Ragas pin.
- **Conditional:** EXT-22 `GatewayEmbeddings`, only if the pinned answer metric needs embeddings (was CR-L4).
- **Rejected:**
  - CR-L8 (scores already exposed; batch size is infra INF-2);
  - CR-L9 (`format_value` exists);
  - CR-L11 (`overlapping_steps` exists).

**Contract:** none required. All needs fit schema v1 (7 metrics ≤ 8, nulls for unmeasured steps, kinds `client, service, retriever, embedder, vector_db, search_index, reranker, llm, evaluator`).

**Infra:** INF-1 (reasoning off), INF-2 (TEI limits).

## 12. Resolved questions (wave 2 review)

- **Q1 License:** the public HF derivative `enelpol/rag-mini-bioasq` (and its upstream `rag-datasets/rag-mini-bioasq`) carries CC-BY-2.5 in its card metadata, and `HuggingFaceFiles` checks it at admission. Attribution goes in `ATTRIBUTION.md` and provenance. No user action needed.
- **Q2 Prices:** decisions ("Cost metric"). Costs are at Go list prices, recorded with the pricing version in `provenance.notes`. If prices rise, shrink n.
- **Q3 n:** keep both judged metrics at n = 60, and grow after the probe if the guard allows.
- **Q4 Ragas metric:** decisions. Use the pinned release's current answer metric (`FactualCorrectness` if `AnswerCorrectness` is legacy). The label stays "Answer correctness" and the tooltip names the metric.
- **Q5 TEI batch size:** infra INF-2 (128 plus auto-truncate). No adapter batching.

## 13. Decisions Taken (revisit candidates)

1. BioASQ (rag-mini-bioasq) over BEIR SciFact: BioASQ ships reference answers (enables answer correctness) and has an unambiguous permissive licence; SciFact's original licence is CC BY-NC 2.0 while its BEIR mirror says CC BY-SA 4.0.
2. Corpus = all passages relevant to any test question (6,081), not the full 40k: realistic topical distractors at ~15% of the embedding cost.
3. Exact vector search (no HNSW) for deterministic step deltas.
4. Generation + judge only on the first and final pipelines; middle steps are retrieval-only and show `—` for generation metrics.
5. RRF `k=60`, 50 candidates per leg, rerank depth 30 (tradeoff step shows 100).
6. Rare-term slice as the measured explanation of the lexical gap (no hand-picked anecdotes; the scene payload is a real sampled question where vector missed and BM25 hit).
