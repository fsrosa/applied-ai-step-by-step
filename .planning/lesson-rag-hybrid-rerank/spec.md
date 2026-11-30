---
state: draft
complexity: medium
ticket: N/A
branch: main
lesson_id: rag-hybrid-rerank
---

# Specification: Lesson `rag-hybrid-rerank` — RAG: naive to hybrid to rerank

Inputs this plan conforms to: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding), `.planning/lesson-contract/spec.md` (confirmed; implemented in `contract/src/lesson_contract/`), `.planning/lab/spec.md` (lab framework, draft), `.planning/infra/spec.md` (draft). Where the lab or infra plans still say `text-embedding-3-small` / 1536 dims, `decisions.md` wins: **`embed` = `bge-m3`, 1024 dims**.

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

All variants share: question → retrieval → (optional) generation. Roles map to aliases via `lab/config/models.toml` (never hard-coded): `generator → chat-small` (`deepseek-v4.1-flash`), `embedder → embed` (`bge-m3`, 1024 d), `reranker → rerank` (TEI CPU `BAAI/bge-reranker-base`), `judge → judge` (`gpt-6-luna`).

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

**Judge**: Ragas (`ragas` pinned at implementation) with `LangchainLLMWrapper(ctx.chat_model(role="judge"))` and `LangchainEmbeddingsWrapper(GatewayEmbeddings(role="embedder"))` (CR-L4). Metrics: `Faithfulness` (claims in the answer supported by the 5 contexts) and `AnswerCorrectness` (factual overlap with the BioASQ ideal answer + semantic similarity, default weights `[0.75, 0.25]`). If the pinned Ragas version only ships the collections API, use `Faithfulness` + `FactualCorrectness(mode="f1")` and rename the metric description accordingly (open question Q4). Judge runs in the evaluation stage (CR-L3), not inside request latency.

## 4. Metrics (`MetricDef`, declared order = chip order)

| id | label | format / precision / unit | better | description (tooltip, final text) | per-sample computation |
|---|---|---|---|---|---|
| `recall_at_10` | `Recall@10` | percent / 0 / null | up | "Share of a question's relevant abstracts found in the top 10 results, capped at 10 (BioASQ judgments). Mean over questions." | `|top10 ∩ relevant| / min(|relevant|, 10)` (pure `retrieval_metrics.recall_at_k` with cap) |
| `mrr_at_10` | `MRR@10` | decimal / 2 / null | up | "Mean reciprocal rank of the first relevant abstract in the top 10 (0 when none)." | `1/rank` of first relevant in top 10, else 0 |
| `faithfulness` | `Faithfulness` | percent / 0 / null | up | "Ragas faithfulness: share of claims in the answer supported by the 5 abstracts sent to the model, judged by an LLM from a different model family. Measured only on steps that generate answers." | Ragas score ∈ [0,1]; `None` if the judge call failed (excluded, counted in diagnostics) |
| `answer_correctness` | `Answer correctness` | percent / 0 / null | up | "Ragas answer correctness against the BioASQ reference answer (factual overlap plus semantic similarity). Measured only on steps that generate answers." | Ragas score ∈ [0,1] |
| `retrieval_p50_ms` | `Retrieval p50` | duration_ms / 0 / null | down | "Median time from question to final top-10 list: query embedding, vector and BM25 search, fusion and rerank, as applicable." | span `retrieval` (CR-L2), p50 type-7 over ok samples |
| `latency_p50_ms` | `Latency p50` | duration_ms / 0 / null | down | "Median end-to-end time from question to answer (retrieval + generation). Excludes evaluation. Measured only on steps that generate answers." | `wall_ms` (judge excluded, CR-L3) |
| `cost_per_1k_usd` | `Cost / 1k questions` | usd / 2 / null | down | "Model cost for 1,000 questions at the gateway's prices: query embedding, rerank and generation. Excludes indexing and evaluation. Measured only on steps that generate answers." | `cost_per_1k(roles=("generator","embedder","reranker"))` |

Aggregators (`metrics.py`): standard `recall_at_k("recall_at_10")`, `mrr("mrr_at_10")`, `mean_score("faithfulness")`, `mean_score("answer_correctness")`, `stage_latency_p("retrieval", 50)` (CR-L2), `latency_p(50)`, `cost_per_1k(...)`. The three generation-dependent aggregators are wrapped by a lesson-local pure `only_if_generated(agg)` that returns `None` when no sample of the variant has a `generator` call, so `null` on retrieval-only steps is produced by measurement, not by authoring.

**Slice diagnostics (prose only, not chips):** per-sample score `has_rare_term: bool` (pure deriver, §8 L1) → slice means of `recall_at_10` per variant for rare / non-rare questions, and the share of rare-term questions. Interpolated with the contract `format_value` using the `recall_at_10` `MetricDef` (CR-L9 helper or lesson-local).

## 5. Claims (export fails if any does not hold — lab E6)

| id | Statement used in prose | `holds(results)` |
|---|---|---|
| C1 | "Vector recall is lower on rare-term questions" (step 2) | `slice(vector_only, rare).recall < slice(vector_only, non_rare).recall` |
| C2 | "BM25 beats vectors on rare-term questions" (step 3) | `slice(bm25_only, rare).recall > slice(vector_only, rare).recall` |
| C3 | "Hybrid RRF beats vector-only recall" (step 4) | `hybrid_rrf.recall_at_10 > vector_only.recall_at_10` |
| C4 | "BM25 retrieval is faster than vector retrieval (no embedding call)" (step 3) | `bm25_only.retrieval_p50_ms < vector_only.retrieval_p50_ms` |
| C5 | "Rerank improves MRR over fusion" (step 5) | `hybrid_rerank.mrr_at_10 > hybrid_rrf.mrr_at_10` |
| C6 | "Rerank adds retrieval latency" (step 5) | `hybrid_rerank.retrieval_p50_ms > hybrid_rrf.retrieval_p50_ms` |
| C7 | "The final pipeline answers more correctly than naive" (steps 5, 7) | `hybrid_rerank.answer_correctness > vector_only.answer_correctness` |
| C8 | "Depth 100 costs far more latency than it adds recall" (step 6) | `rerank_depth_100.retrieval_p50_ms ≥ 1.5 × hybrid_rerank.retrieval_p50_ms` and `rerank_depth_100.recall_at_10 − hybrid_rerank.recall_at_10 < 0.05` |

Rule for prose: when `lab report` flags overlapping CIs for a compared pair, the sentence must say "moved from X to Y" without "improves"/"drops", and the related claim is removed. Faithfulness is reported, not claimed (no hypothesis direction is asserted for it).

## 6. Cost estimate (OpenCode prices, verified 2026-11-30 at https://opencode.ai/docs/zen/)

Prices per 1M tokens: `deepseek-v4.1-flash` input **$0.12** / output **$0.48** / cached read $0.0024 (current "60% off" promotion; list $0.30 / $1.20 / $0.006). `gpt-6-luna` (≤ 272K context) input **$0.10** / output **$0.50** / cached read $0.01. `bge-m3` **$0.01** input. TEI rerank: $0 (self-hosted CPU).

Token assumptions (tiktoken estimates; replaced by provider `usage` after the probe): abstract ≈ 450 tokens (bge-m3 tokenizer on biomedical text runs ≈ 1.2× tiktoken); generation call ≈ 2,525 input (5 × 450 + 250 instructions + 25 question), ≈ 120 output (cap 300). Ragas per answered question ≈ 8,650 input / 1,300 output (faithfulness: statement extraction + NLI over 2,250 context tokens; answer correctness: statement extraction ×2 + classification; prompts include few-shot examples) + ≈ 300 embedding tokens.

| Item | Tokens | Promo price | List price |
|---|---|---|---|
| Index corpus (once, `prepare`): 6,081 × 450 | 2.74 M embed | $0.027 | $0.027 |
| Query embeddings: 60 × 4 vector variants × 25 | 6 k embed | < $0.001 | < $0.001 |
| Generation: 2 variants × 60 = 120 calls | 303 k in / 14 k out | $0.043 | $0.108 |
| Ragas judge: 120 answers | 1.04 M in / 156 k out (+36 k embed) | $0.182 | $0.182 |
| Warmup (2 calls/alias) | ~2 k | < $0.001 | < $0.001 |
| **Total** | | **≈ $0.25** | **≈ $0.32** |
| With lab `safety_factor = 1.5` (pre-run guard) | | ≈ $0.38 ✓ | ≈ $0.48 ✓ |

Why `n = 60`: at `n = 80` the promo total is ≈ $0.33 (≈ $0.49 with the safety factor, too tight; list price fails the guard). Retrieval CIs at n=60 are ±≈8 pp per variant; comparisons are paired on the same questions (CR-L11 asks `lab report` for paired bootstrap deltas). **Probe plan:** `lab run rag-hybrid-rerank --sample 5`, then `lab report`; if the measured per-answer judge cost is ≤ 60% of the estimate, grow to `--sample 100` (prefix property reuses the first 60). Retrieval-only variants cost < $0.001 at any n.

Rerank and retrieval-only variants add no API cost. Total lesson budget share: ≈ 5–7% of the US$ 5 cap.

## 7. Resources

- **pgvector** (`lab-postgres`, `PGVECTOR_URL`): table `lab_rag_hybrid_rerank_passages` (`id bigint primary key` = PMID, `text text`, `embedding vector(1024)`), created by `PgVectorStore.ensure_collection("passages", 1024, index="exact")` (CR-L7). **Exact cosine scan, no ANN index**: 6,081 rows scan in a few ms and exact search keeps vector results deterministic, so step deltas are not polluted by HNSW recall noise. Query: `ORDER BY embedding <=> $1 LIMIT k`.
- **BM25**: `Bm25Index` (`rank_bm25.BM25Okapi`) built in `prepare` over the same 6,081 passages with the shared tokenizer (`lab/src/lab/retrieval/tokenize.py`, CR-L5): lowercase, split on whitespace and punctuation except intra-token `-` and digits (`IL-6`, `H3K27` stay whole), English stopword list, no stemming. In-process, no network (decisions.md).
- **Reranker**: TEI CPU `BAAI/bge-reranker-base` via LiteLLM `rerank` alias (fallback `TEI_RERANK_URL`), `truncate=true` (max 512 tokens per pair). **Infra note:** TEI's default `--max-client-batch-size` is 32; `rerank_depth_100` sends 100 documents per request. Either set `MAX_CLIENT_BATCH_SIZE=128` on `tei-rerank` (preferred, infra change I-1) or the `GatewayReranker` adapter splits into batches of 32 and records the summed latency.
- **Embeddings**: `embed` alias (`bge-m3`, 1024 d) via LiteLLM, batches of 64 in `prepare`.
- **Artifacts** (`lab/.cache/artifacts/rag-hybrid-rerank/<prepare_version>-<revision>/`): corpus embeddings (npy), BM25 tokenized corpus, document-frequency table used by `has_rare_term`.
- No OCR, no new containers (TEI already in infra).

## 8. Layered Architecture Plan (Inside-Out)

Paths relative to repo root; `P/` = `lab/src/lab/lessons/rag_hybrid_rerank/`, `R/` = `lab/src/lab/retrieval/` (shared, CR-L5).

- **Layer 1: Derivers (pure)**
  - `R/fusion.py`: `rrf(rankings: Sequence[Sequence[str]], k: int = 60, top_n: int) -> list[tuple[str, float]]` (ties broken by best single rank, then id).
  - `R/tokenize.py`: `bm25_tokens(text) -> list[str]` (rules in §7), `STOPWORDS`.
  - `P/text.py`: `document_frequencies(token_lists) -> dict[str,int]`; `rare_terms(question, df, max_df=3) -> list[str]` (token with corpus df ≤ 3 **and** shape of an identifier: contains a digit, or ≥ 2 uppercase letters, or a hyphen between alphanumerics); `has_rare_term(...) -> bool`.
  - `P/dataset.py` (parsing part): `parse_questions(rows) -> list[BioAsqSample]`, `build_corpus(passages, questions) -> list[Passage]` (union of relevant ids, drop < 20 chars, sorted by PMID).
  - `P/prompts.py`: `render_messages(question, passages) -> tuple[Message, ...]`, `PROMPT_VERSION`.
  - `P/scoring.py`: `score(sample, output) -> Scores` = `{recall_at_10, mrr_at_10, has_rare_term, faithfulness, answer_correctness}` (judge scores copied from `output.eval`, CR-L3).
  - `P/slices.py`: `slice_mean(records, score_key, where) -> float | None`, `rare_share(records)`.
  - `P/metrics.py`: `METRICS: list[MetricSpec]`, `only_if_generated`.
  - `P/scenes.py`: one pure function per step returning `Scene` (uses `lesson_contract.authoring`), parameterised by measured values for badges/payloads.
  - `P/narrative.py`: `build_lesson(results) -> Lesson`, `CLAIMS`.
- **Layer 2: Orchestration**
  - `P/variants.py`: the 5 `Variant`s (`run(sample, ctx, resources)`; retrieval inside `ctx.span("retrieval")`; vector and BM25 legs concurrent via `asyncio.gather`; generation via `ctx.llm.complete(role="generator")`). Output model `RagOutput(retrieved: list[int], context_ids: list[int], answer: str | None, eval: dict[str, float | None])`.
  - `P/judge.py`: `evaluate(sample, output, ectx) -> Scores` running Ragas `Faithfulness` + `AnswerCorrectness` through the judge role (CR-L3/L4); skipped when `answer is None`.
  - `P/__init__.py`: `LESSON = LessonModule(id="rag-hybrid-rerank", roles={"generator","embedder","reranker","judge"}, dataset=SOURCE, default_sample=60, sample_seed=20261130, stratify=False, variants=…, score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, prepare_version="1")`.
  - `P/prepare.py`: `prepare(pctx, samples) -> RagResources` (embed + upsert corpus once, build BM25, df table; artifact-cached).
- **Layer 3: Adapters** (framework-owned; this lesson only configures): `PgVectorStore`, `Bm25Index`, `GatewayEmbedder`, `GatewayReranker`/`TeiReranker`, `HuggingFaceFiles`, `LiteLLMGateway`, `GatewayChatModel`, `GatewayEmbeddings` (CR-L4).
- **Layer 4: Entrypoints**: registry entry in `lab/src/lab/lessons/__init__.py`; CLI unchanged (`lab run|report|export rag-hybrid-rerank`).

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/rag_hybrid_rerank/{__init__,dataset,text,prompts,prepare,variants,judge,scoring,slices,metrics,scenes,narrative}.py`; `lab/src/lab/retrieval/{__init__,fusion,tokenize}.py` (if CR-L5 accepted; else under the lesson package); `lab/tests/lessons/rag_hybrid_rerank/{test_fusion,test_tokenize,test_text,test_scoring,test_slices,test_build_lesson,test_replay}.py`; fixtures `lab/tests/fixtures/datasets/rag-hybrid-rerank/{questions.parquet,passages.parquet,ATTRIBUTION.md}`, `lab/tests/fixtures/results/rag-hybrid-rerank/*.jsonl`, `lab/tests/fixtures/cassettes/rag-hybrid-rerank/` (≤ 5 samples per variant, decisions.md).
- **Modify:** `lab/src/lab/lessons/__init__.py` (register), `lab/datasets.lock.toml` (via `lab datasets lock`), `lab/config/models.toml` (no per-lesson override needed), `lessons/rag-hybrid-rerank.json` (via `lab export` only), `lessons/catalog.json` (via `lab publish` only).
- **Infra (request, owned by the infra plan):** I-1 `tei-rerank` env `MAX_CLIENT_BATCH_SIZE=128`.

## 10. Testing & Verification Strategy

- **Unit (Layer 1, business language):** `test_rrf_ranks_a_document_found_by_both_retrievers_above_one_found_by_either_alone`; `test_rrf_is_stable_for_ties`; `test_bm25_tokens_keep_gene_symbols_and_interleukins_whole` (`IL-6`, `H3K27me3`, `Neu5Gc`); `test_rare_term_detection_ignores_common_words_with_low_df`; `test_recall_is_capped_at_k_when_a_question_has_more_relevant_abstracts_than_slots`; `test_mrr_is_zero_when_nothing_relevant_is_retrieved`; `test_corpus_is_the_union_of_relevant_passages_minus_empty_ones`; `test_generation_metrics_are_null_for_retrieval_only_variants`; scoring against real fixture rows.
- **Lesson tests:** `build_lesson(recorded results fixture)` validates against the contract (all rules incl. L4, L5, L9, L10, L15, L21, L22); claims hold on the fixture; `lab run rag-hybrid-rerank --offline --sample 5` replays cassettes; every badge/payload number equals a `results` value (no literals: a test greps the built lesson's numbers back to `results`).
- **Integration:** `prepare` against a local pgvector (`pg` marker, skipped in CI) with `HashEmbedder`; reranker adapter batch split (if I-1 declined) with `respx`.
- **Live (manual, budgeted):** `lab doctor` → `lab run … --sample 5` → `lab report` (cost per answer) → decide n → full run → `lab report` (CIs, flagged pairs) → `lab export` → `make contract-check`.
- **Realistic seed data:** the committed 10-question BioASQ subset (with real relevant PMIDs and abstracts) and recorded SampleRecords from the probe run.

## 11. Change Requests

**Lab framework** (to `.planning/lab/spec.md`; shared with the other lesson plans, same numbering):
- **CR-L2 Stage timings:** `SampleRecord.spans: dict[str, float]` (ms) filled by `with ctx.span("retrieval")` (perf_counter), aggregator `stage_latency_p(stage, q)`. Needed for `retrieval_p50_ms`. Workaround: variant writes `retrieval_ms` into its output and a lesson-local aggregator reads it (variants then read the clock themselves).
- **CR-L3 Evaluation stage:** `LessonModule.evaluate: Callable[[S, O, EvalContext], Awaitable[Scores]] | None`, executed after `variant.run`, metered under role `judge`, **excluded from `wall_ms`**, cached in the `SampleRecord`, replayable from cassettes. Ragas cannot run inside the pure `score`. Workaround: judge inside `run` and subtract its time via `excluded_ms` (misuses the transport-retry field).
- **CR-L4 `GatewayEmbeddings`:** LangChain `Embeddings` over the metered `Embedder` port (role-tagged), for Ragas `AnswerCorrectness` semantic similarity.
- **CR-L5 Shared retrieval derivers:** `lab/src/lab/retrieval/` (fusion, tokenize, chunking) used by this lesson, `chunking-ocr-ingestion` and `capstone-document-qa`; avoids lesson-to-lesson imports.
- **CR-L7 Exact vector search:** `ensure_collection(name, dim, index: Literal["exact","hnsw"] = "hnsw")`.
- **CR-L8 Rerank scores:** `RerankResult` exposes per-document normalised scores (TEI default sigmoid) and the adapter batches transparently when `top_n`/docs exceed the server limit.
- **CR-L9 Slice formatting helper:** `lab.authoring.fmt_value(results, metric_id, value)` (format any measured value, e.g. a slice mean, with a declared `MetricDef`).
- **CR-L11 Paired deltas in `lab report`:** paired bootstrap CI for adjacent-step differences on shared sample ids (same questions across variants).

**Contract:** none required. All needs fit schema v1 (7 metrics ≤ 8, nulls for unmeasured steps, kinds `client, service, retriever, embedder, vector_db, search_index, reranker, llm, evaluator`).

**Infra:** I-1 (above).

## 12. Open Questions

- **Q1 License wording:** HF and BioASQ state CC BY 2.5; the BioASQ site itself requires registration to download. We use the public HF derivative. OK to publish under that attribution?
- **Q2 Promo pricing:** `pricing.toml` will record today's promotional DeepSeek price. `cost_per_1k_usd` shown on the site will change if the promotion ends and the lesson is re-run. Record promo vs list in `provenance.notes` (proposed) or price at list?
- **Q3 n=60 vs fewer judged metrics:** alternative is `n=100` with answer correctness only (drops faithfulness; promo ≈ $0.25, list ≈ $0.36 → list fails the 1.5× guard at n=100, passes at n=90). Proposed: keep both metrics, n=60, grow after the probe.
- **Q4 Ragas version:** legacy `AnswerCorrectness` vs collections `FactualCorrectness`. Decide at implementation; metric label stays "Answer correctness".
- **Q5 TEI batch size:** infra env change (I-1) or adapter batching (CR-L8)?

## 13. Decisions Taken (revisit candidates)

1. BioASQ (rag-mini-bioasq) over BEIR SciFact: BioASQ ships reference answers (enables answer correctness) and has an unambiguous permissive licence; SciFact's original licence is CC BY-NC 2.0 while its BEIR mirror says CC BY-SA 4.0.
2. Corpus = all passages relevant to any test question (6,081), not the full 40k: realistic topical distractors at ~15% of the embedding cost.
3. Exact vector search (no HNSW) for deterministic step deltas.
4. Generation + judge only on the first and final pipelines; middle steps are retrieval-only and show `—` for generation metrics.
5. RRF `k=60`, 50 candidates per leg, rerank depth 30 (tradeoff step shows 100).
6. Rare-term slice as the measured explanation of the lexical gap (no hand-picked anecdotes; the scene payload is a real sampled question where vector missed and BM25 hit).
