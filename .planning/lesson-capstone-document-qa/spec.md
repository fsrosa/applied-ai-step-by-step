---
state: confirmed
complexity: medium
ticket: N/A
branch: main
lesson_id: capstone-document-qa
---

# Specification: Lesson `capstone-document-qa` — Capstone: document Q&A, end to end

Inputs this plan conforms to: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding), `.planning/lesson-contract/spec.md` (implemented in `contract/src/lesson_contract/`), `.planning/lab-extensions/spec.md` (EXT ids) and `.planning/infra-extensions/spec.md` (INF ids). Where older drafts disagree with `decisions.md`, `decisions.md` wins: provider OpenCode Go, `embed` = `qwen3-embedding-8b` with `dimensions: 1024`, costs at Go list prices.

## 1. Summary & Goals

**Problem.** A "chat with this paper" assistant answers questions about NLP research papers (PDFs). Users ask things the paper answers, and things it does not. A naive RAG pipeline answers both kinds with the same confidence, cites nothing, and gives no way to tell a retrieval failure from a generation failure. The capstone builds the full pipeline step by step and measures what each piece buys:

1. naive RAG: PDF text layer, fixed chunks, vector top-5, free-text answer (problem),
2. the same run read differently: confident answers to unanswerable questions (problem),
3. section-aware ingestion + hybrid retrieval + rerank (technique),
4. structured answers with citations (technique),
5. guardrails: a retrieval-confidence gate before the LLM and a citation validator after it (technique),
6. a stricter gate: abstention vs coverage (tradeoff),
7. evals and traces: separating retrieval failures from generation failures (technique),
8. recap.

Goals:
- Every number measured by the lab on a fixed, public, licensed sample (Qasper, CC BY 4.0).
- Answer correctness (Ragas `FactualCorrectness`, or `AnswerCorrectness` if it is still current in the pinned release; decisions), citation accuracy, abstention accuracy, latency p50, cost per 1k requests and LLM calls per request, all on the same 80 questions (40 answerable, 40 unanswerable).
- Fits the **US$ 0.50 per-lesson cap** including judge calls and embeddings (§6).
- Independent: own problem (research-paper Q&A), own dataset (Qasper). Not BioASQ (`rag-hybrid-rerank`), not ViDoRe Industrial (`chunking-ocr-ingestion`). Techniques are re-implemented through shared framework code (EXT-18 retrieval derivers, EXT-14 conversion), not by importing other lessons.

Non-goals: multi-document questions, conversation memory, OCR (papers are born-digital; Docling OCR stays off), fine-tuning, an agent loop, `chat-large` (decisions: unused in lesson 9 unless the small model fails a complex step).

## 2. Dataset

| Field | Value |
|---|---|
| Name (provenance) | `Qasper (test split, unanimous-answerability subset)` |
| URL | https://huggingface.co/datasets/allenai/qasper |
| License | **CC-BY-4.0** (HF card metadata `license: cc-by-4.0`, verified 2026-11-30 via `https://huggingface.co/api/datasets/allenai/qasper`; matches the Qasper paper and AllenAI release page). Not gated. Annotations only; the papers are arXiv PDFs under their own licences (see "PDF source"). |
| Upstream | Dasigi et al., *A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers*, NAACL 2021. Questions written from title + abstract only, answered by NLP practitioners from the full paper, with evidence paragraphs and an explicit "unanswerable" label. |
| Revision pin | parquet conversion `refs/convert/parquet` @ `06806e4608976fc2fac0a090ac425d5b2b29caf4` (repo `main` @ `fdc9d82…`, script-based; the parquet branch is used so no dataset script runs). |
| Files (sha256 measured 2026-11-30) | `qasper/test/0000.parquet` `206d05a86672dc330a47de4ff95eb0042d5ce0c74a84885bc3d15c36ae67b86e` (416 papers); `qasper/validation/0000.parquet` `089781b91c337d348dd9e8b57cc8adc100ed2d9cab84a6127402bcccf1559222` (281 papers, calibration only). |
| `redistributable` | `True` for annotations (CC BY 4.0). PDFs are **not** committed or redistributed; fixtures use Qasper's `full_text` for one paper plus a recorded Docling JSON for a CC-BY arXiv paper chosen at implementation (§12). |

**PDF source.** `https://arxiv.org/pdf/<paper_id>v1` (Qasper ids are arXiv ids). `v1` is pinned; the sha256 of every fetched PDF is written to `lab/datasets.lock.toml` by `lab datasets lock` and verified on every fetch. The PDFs are a second dataset of the source (EXT-5 `extra_infos`: `HttpFiles(min_interval_s=3.0, user_agent="applied-ai-lab/<version> (+repo URL)")`, `DatasetInfo(name="arXiv PDFs of the Qasper papers", license="arXiv per-paper licences", redistributable=False)`, `sample_size` 0). Fetching respects arXiv's API terms (one request every 3 s, descriptive User-Agent): ≈ 82 PDFs ≈ 4 minutes, once. Lesson pages quote at most 120 characters from any paper, with paper title and arXiv id.

Measured facts (2026-11-30, pinned parquet files):
- Test split: 79 questions where **every** annotator marked "unanswerable", spread over **62 papers**. The same 62 papers hold **141** questions where every annotator answered and every annotator gave evidence. Answer types of those 141 (first annotator): 86 extractive, 35 free-form, 20 yes/no.
- Papers in that set: median ≈ 2,300 words of body text (p10 1,330, p90 4,210); ≈ 10% of evidence items are `FLOAT SELECTED` (a table or figure caption).
- Validation split: 60 unanimous-unanswerable questions over 51 papers, 144 answerable-with-evidence in those papers.

**Subset (deterministic):**
- **Labels.** `answerable` = all annotators answered and all gave evidence; `unanswerable` = all annotators marked unanswerable. Mixed-label questions are excluded (no ambiguous ground truth).
- **Questions.** Candidates = the 79 + 141 questions from the 62 papers above. `stratify = True` on `stratum ∈ {answerable, unanswerable}`, round-robin seeded prefix sample (`sample_seed = 20261130`), **`default_sample = 80`** = 40 + 40. A 50/50 split makes plain accuracy equal to balanced accuracy and gives the abstention metric enough negatives; real traffic has fewer unanswerable questions (stated in the metric tooltip and in step 2; decisions).
- **Corpus.** The PDFs of **all 62** candidate papers, whatever the selection. `prepare` artifacts must not depend on the selected samples (EXT-8 rule), so `prepare` reads the full candidate list from the pinned parquet through `pctx.files`. Each question is asked **about its own paper**: retrieval is filtered by `paper_id` (vector `WHERE paper_id = $2`; one in-process BM25 index per paper). This is the "chat with this document" setting.
- **Calibration set** (prepare only, no LLM): 20 unanswerable + 20 answerable validation questions (seeded, round-robin over papers, ≤ 20 papers), read from `qasper/validation/0000.parquet` through `pctx.files` (EXT-8). Their rerank scores come from `pctx.reranker` (EXT-8, metered as prepare spend). Used only to choose the gate thresholds (§3), never scored.
- **Reference answers for the judge** (pure): first annotator's answer; yes/no → "Yes." / "No."; extractive → spans joined with "; "; free-form → text as is.
- **Evidence mapping** (pure, in `prepare`): an evidence paragraph maps to a chunk when ≥ 60% of its normalised tokens (lowercase, `INLINEFORM\d+`, `DISPLAYFORM\d+`, `FIGREF\d+`, `TABREF\d+`, `BIBREF\d+`, `SECREF\d+` removed) are contained in the chunk; `FLOAT SELECTED: <caption>` maps by caption match. Coverage (answerable questions with ≥ 1 mapped evidence item) is computed in `prepare`, stored in the artifact, and copied into every variant output, so prose reads it from records (`{facts.coverage}`; CR-L1 rejected). **Fallback (decisions: "Capstone"):** if coverage of the section-chunk variant is < 85%, ingestion switches to Qasper's `full_text` (same section chunker), the lesson says so in `provenance.notes`, and Docling is used for the naive/structured comparison only (decision recorded in §13).
- Primary `DatasetInfo(name="Qasper (test split, unanimous-answerability subset)", url="https://huggingface.co/datasets/allenai/qasper", license="CC-BY-4.0", revision="06806e46…", subset="80 questions (40 answerable, 40 unanswerable) about 62 NLP papers; arXiv v1 PDFs", redistributable=True)`, plus the arXiv PDF info above in `extra_infos` (EXT-5).

Records (`dataset.py`, frozen Pydantic): `PaperQuestion(id: str (question_id), stratum: Literal["answerable","unanswerable"], paper_id: str, question: str, reference_answer: str | None, evidence: tuple[str, ...], answer_type: Literal["extractive","free_form","yes_no","none"])`; `Paper(paper_id, title, pdf_sha256)`.

## 3. Variants (one per measured step)

Roles → aliases via `lab/config/models.toml`: `generator → chat-small` (`deepseek-v4.1-flash`), `embedder → embed` (`qwen3-embedding-8b`), `reranker → rerank` (TEI CPU `BAAI/bge-reranker-base`), `judge → judge` (`gpt-6-luna`). Docling (INF-3) runs only in the one-off `lab convert` step (EXT-14), never in `prepare` or `run`.

| Variant id | Steps | Ingestion | Retrieval (per paper) | Answer | Guardrails |
|---|---|---|---|---|---|
| `naive_rag` | `naive`, `confidently-wrong` | pypdf text layer (`PypdfTextExtractor`, EXT-14) → fixed 400-token windows | vector top-5 | free text | none |
| `hybrid_rerank` | `retrieval` | Docling (`ConvertOptions(ocr="off", table_mode="fast")`, EXT-14) → section chunks ≤ 450 tokens with heading path | vector top-30 ∥ BM25 top-30 → RRF (`k=60`) top-30 → rerank → top-5 | free text (same prompt as naive) | none |
| `cited_answers` | `citations` | as `hybrid_rerank` | as `hybrid_rerank` | JSON `{answerable, answer, citations}`; chunks labelled `C1…C5` | none (invalid ids are scored as wrong) |
| `guarded` | `guardrails`, `evals-traces`, `recap` | as `hybrid_rerank` | as `hybrid_rerank` | as `cited_answers` | gate: abstain without an LLM call if max rerank score < τ; validator: ids must exist and each cited chunk must share ≥ 1 content token with the answer → one retry with the error, then abstain |
| `strict_gate` | `strict-gate` | as `hybrid_rerank` | as `hybrid_rerank` | as `cited_answers` | as `guarded`, threshold τ_strict |

Why 450 tokens: the reranker truncates at 512 tokens per (question, chunk) pair; 450 + question fits. Chunk token counts use a different tokenizer from the reranker's, so the TEI `--auto-truncate` flag (INF-2) is the safety net for pairs that still exceed 512.

**Thresholds (computed in `prepare`, pure function of calibration scores, stored in the artifact and copied into the outputs of `guarded` and `strict_gate`, so prose reads `{facts.tau}` and `{facts.tau_strict}` from records):** gate score = max rerank score (as returned by TEI, `RerankResult.score`) over the 30 candidates; calibration and test use the same scale. τ = the threshold that maximises balanced accuracy of "score ≥ τ ⇔ answerable" on the calibration set (ties → lower τ). τ_strict = the lowest threshold whose unanswerable recall on the calibration set is ≥ 0.90. If τ_strict == τ, the tradeoff step still runs; prose reports the measured difference only (claims C4 adapt, §5).

**Prompts** (`prompts.py`, versioned):
- Free text (naive, hybrid): "Answer the question about the paper using only the numbered excerpts. Answer in at most 3 sentences." No abstention instruction: the baseline is what most quick prototypes ship.
- Structured (cited, guarded, strict): "Answer using only the excerpts C1–C5. If they do not contain the answer, set `answerable` to false and leave `answer` empty. Cite the excerpts you used." JSON schema via `ctx.chat("generator", messages, response_format=...)` (lesson 1 pattern): `CitedAnswer(answerable: bool, answer: str, citations: list[Literal["C1",…,"C5"]])`. Schema enforcement is the gateway's `response_format: json_schema`; parse failures count as a failed sample (lab error accounting), not as abstentions.
- `max_tokens = 300`, `temperature = 0`.

**Free-text abstention detector** (`is_refusal`, pure regex, unit-tested on recorded outputs): "not (mentioned|stated|specified|provided|discussed)", "does not (say|mention|specify|provide|contain)", "no information", "cannot be determined", "unanswerable", "not enough information".

## 4. Metrics (`MetricDef`, declared order = chip order)

| id | label | format / precision / unit | better | description (tooltip, final text) | per-sample computation |
|---|---|---|---|---|---|
| `answer_correctness` | `Answer correctness` | percent / 0 / null | up | "Ragas answer correctness against the Qasper reference answer, on answerable questions. An abstention scores 0. Judged by an LLM from a different model family." | answerable only: abstained → 0; else Ragas score ∈ [0,1]; unanswerable → `None` (not in mean) |
| `citation_accuracy` | `Citation accuracy` | percent / 0 / null | up | "Share of answered, answerable questions whose citations are all valid excerpt ids and include at least one excerpt that contains the human-marked evidence. Measured only on steps that cite." | answerable ∧ answered ∧ evidence mapped: 1 if all ids ∈ {C1..C5} and ≥ 1 cited chunk ∈ mapped evidence chunks, else 0; otherwise `None`. Free-text variants: `None` for every sample → chip `—` |
| `abstention_accuracy` | `Abstention accuracy` | percent / 0 / null | up | "Share of questions where the assistant answered or abstained correctly: answer when the paper answers it, abstain when it does not. Half the questions are unanswerable, so this equals balanced accuracy; real users ask fewer unanswerable questions." | `1 if abstained == (stratum == "unanswerable") else 0`; abstained = `is_refusal(text)` (free text) or `not answerable` / gate / validator abstain (structured) |
| `latency_p50_ms` | `Latency p50` | duration_ms / 0 / null | down | "Median time from question to final response, including retrieval, rerank, guardrails and retries. Excludes evaluation." | `wall_ms`; the judge runs last inside `ctx.unmeasured()` (EXT-12) |
| `cost_per_1k_usd` | `Cost / 1k requests` | usd / 2 / null | down | "Model cost for 1,000 requests at the gateway's prices: query embedding, rerank and generation including retries. Excludes ingestion and evaluation." | `cost_per_1k(roles=("generator","embedder","reranker"))` |
| `llm_calls_per_request` | `LLM calls / request` | decimal / 2 / calls | down | "Mean number of generation calls per request. The gate can skip the call (0); a failed citation check triggers one retry (2)." | `llm_calls_per_request(roles=("generator",))`; judge calls are overhead and not counted |

Aggregators: `mean_score` for the first three (ignoring `None`), `latency_p(50)`, `cost_per_1k(...)`, `llm_calls_per_request(...)` (existing `aggregate.py` functions; the MetricDefs come from `metric_defs` factories where one exists).

**Diagnostics (prose and claims only, not chips; pure per-sample scores):**
- `answered_unanswerable`: unanswerable ∧ not abstained → slice rate "answers to unanswerable questions" (steps 2, 5, 6).
- `abstained_answerable`: answerable ∧ abstained → "answerable questions refused" (steps 5, 6).
- `evidence_in_context`: answerable ∧ any mapped evidence chunk among the 5 context chunks.
- `failure_class` for answerable samples with Ragas < 0.5 or abstained: `retrieval` (evidence not in context), `generation` (evidence in context), `unmapped` (no evidence mapping). Step 7 reports the shares.
- `gated`: abstained by the gate (0 LLM calls); `retried`: validator retry happened.
- `invalid_citation`: answered ∧ any cited id outside the context (claim C5).

## 5. Claims (lab E6)

| id | Statement used in prose | `holds(results)` |
|---|---|---|
| C1 | "The naive pipeline answers most unanswerable questions" (step 2) | `rate(naive_rag, answered_unanswerable) > 0.5` |
| C2 | "Better retrieval raises answer correctness" (step 3) | `hybrid_rerank.answer_correctness > naive_rag.answer_correctness` |
| C3 | "Guardrails raise abstention accuracy over structured answers alone" (step 5) | `guarded.abstention_accuracy > cited_answers.abstention_accuracy` |
| C4 | "A stricter gate refuses more unanswerable questions and more answerable ones" (step 6) | `rate(strict_gate, answered_unanswerable) ≤ rate(guarded, answered_unanswerable)` and `rate(strict_gate, abstained_answerable) > rate(guarded, abstained_answerable)` |
| C5 | "Every answer the guarded pipeline returns has valid citation ids" (step 5) | `invalid_citation_rate(guarded) == 0` over answered samples |
| C6 | "From naive to guarded, abstention accuracy goes up" (step 8) | `guarded.abstention_accuracy > naive_rag.abstention_accuracy` |

Same prose rule as the other lessons: when `lab report` flags the pair in `overlapping_steps`, the sentence uses `differs` (EXT-19), says "moved from X to Y", and the claim is dropped (CR-L11 rejected). Answer correctness of `guarded` vs `hybrid_rerank` is reported, not claimed (abstentions can lower it).

## 6. Cost estimate (OpenCode Go list prices, `GET https://opencode.ai/inference/go/v1/models` on 2026-11-30, `pricing.toml` version `2026-11-30-go`)

Prices per 1M tokens: `deepseek-v4.1-flash` input **$0.15** / output **$0.60**; `gpt-6-luna` input **$0.10** / output **$0.50**; `qwen3-embedding-8b` **$0.01**. TEI rerank and Docling: $0 (local CPU). Costs are at list price (decisions: "Cost metric"); runs avoid Go's 2× windows (weekdays 01–04 and 06–10 UTC).

Assumptions (replaced by provider `usage` after the probe): generation call ≈ 2,450 input (5 × 450 + 200 instructions/schema) and ≈ 130 output → **$0.00045** per call. Ragas answer metric per judged answer ≈ 5,000 input / 460 output (statement extraction for answer and reference + classification, with few-shot prompts) → **$0.00073**. Judge runs only on answered, answerable samples.

| Item | Count | Cost |
|---|---|---|
| Ingestion embeddings (`prepare`, EXT-9 line): 62 papers × ≈ 3,500 tokens × 2 chunkings + ≤ 20 calibration papers | ≈ 0.6 M tokens | $0.006 |
| Query embeddings: 80 × 5 variants (+ 40 calibration) | ≈ 15 k | < $0.001 |
| Generation: 80 × 3 (naive, hybrid, cited) + guarded ≈ 70 (gated skip, retries add) + strict ≈ 60 | ≈ 370 calls | $0.165 |
| Ragas judge: answered answerable ≈ 40 + 40 + 35 + 30 + 20 | ≈ 165 | $0.12 |
| Ragas embeddings (only if the pinned metric needs them, EXT-22) | ≈ 30 k | < $0.001 |
| Warmup | — | < $0.001 |
| **Total (n = 80)** | | **≈ $0.29** |
| × `safety_factor 1.5` | | ≈ $0.44 ✓ |

Probe plan: `lab run capstone-document-qa --sample 6` (3 + 3), `lab report`, then the full run at the n the guard allows. If the probe shows a higher per-call cost, n shrinks to 60 (30 + 30; the prefix property keeps it the first 60 of the n = 80 order). Judge calls on `gpt-6-luna` draw about 4× their list cost from the Go allowance (infra README), so the run is scheduled with the Go usage window in mind (EXT-24 stops cleanly on `rate-limited`). CIs at n = 80 are ±≈ 11 pp on 40-question halves; comparisons are paired.

## 7. Resources

- **Docling** (INF-3, shared with `chunking-ocr-ingestion`): `docling-serve-cpu` with `do_ocr=false`, layout model on, `table_mode=fast`. 62 papers × ≈ 10 pages ≈ 620 pages; ≈ 1 s/page on CPU → ≈ 10–15 min, once, through `lab convert capstone-document-qa` (EXT-14 conversion cache). `LessonModule.documents` lists all 62 papers, independent of the selection. Live order: `make ocr-up` → `lab convert` → `make ocr-down` → `lab run` (prepare needs TEI for calibration, which `ocr-up` may stop).
- **pgvector**: table `lab_capstone_document_qa_chunks` (`id text primary key` = `<variant_family>:<paper_id>:<n>`, `paper_id text`, `family text` (`fixed` | `section`), `text text`, `heading_path text`, `embedding vector(1024)`), created by `pctx.vector_store("chunks", 1024, exact=True)` (EXT-13), btree index `(family, paper_id)`; exact cosine with `where={"paper_id": …, "family": …}` (existing `VectorStore.search`). ≈ 62 papers × ≈ 15 chunks × 2 families ≈ 2k rows.
- **BM25**: in-process, one index per paper over section chunks, built with `pctx.keyword_index(tokenizer=tokenize)` and the shared tokenizer from `lab/src/lab/retrieval/tokenize.py` (EXT-18).
- **Reranker**: TEI `bge-reranker-base`, 30 docs per request (within today's `--max-client-batch-size 64`). Scores come from `RerankResult` (CR-L8 rejected). INF-2's `--auto-truncate` is the only infra change this lesson relies on.
- **Langfuse**: one trace per request with stage spans `retrieve`, `rerank`, `gate`, `generate`, `validate` (`ctx.stage`, EXT-11; non-blocking here, the scene does not depend on it) and the judge inside `ctx.unmeasured()`. The step 7 scene shows the trace shape; `trace_url` stays null (decisions: "Trace links").
- **Artifacts** (`lab/.cache/artifacts/capstone-document-qa/<prepare_version>-<revision>/`): chunks per family, evidence maps, coverage, calibration scores, thresholds. PDFs live in the dataset cache (local only, never committed); conversions in `artifacts/conversions/` (EXT-14).
- No new container beyond INF-3.

## 8. Layered Architecture Plan (Inside-Out)

`P/` = `lab/src/lab/lessons/capstone_document_qa/`, `R/` = `lab/src/lab/retrieval/` (EXT-18).

- **Layer 1: Derivers (pure)**
  - `R/chunking.py` (shared): `fixed_windows`, `section_chunks(items, max_tokens)` (heading path, tables whole up to cap).
  - `R/fusion.py`, `R/tokenize.py` (shared, EXT-18).
  - `P/dataset.py`: `label(answers) -> stratum | None`, `reference_answer(answer) -> str`, `parse(rows) -> list[PaperQuestion]`, `candidate_papers(questions)`.
  - `P/evidence.py`: `normalise(text)`, `maps_to(evidence, chunk) -> bool`, `evidence_chunks(question, chunks) -> frozenset[str]`, `coverage(...)`.
  - `P/thresholds.py`: `best_balanced_threshold(scores, labels)`, `strict_threshold(scores, labels, min_unanswerable_recall=0.9)`.
  - `P/guardrails.py`: `gate(rerank_scores, tau) -> bool`, `validate_citations(answer: CitedAnswer, context_ids, chunk_texts) -> list[str]` (error messages), `is_refusal(text)`.
  - `P/prompts.py`: `free_text_messages`, `cited_messages(question, chunks, error: str | None)`, `PROMPT_VERSION`.
  - `P/scoring.py`: `score(sample, output) -> Scores` (all §4 scores and diagnostics; judge score from `output.eval`).
  - `P/metrics.py`, `P/scenes.py`, `P/narrative.py` (`build_lesson`, `CLAIMS`).
- **Layer 2: Orchestration**
  - `P/documents.py`: `documents(fetcher) -> list[DocumentRef]` for the 62 papers (EXT-14).
  - `P/prepare.py`: read the full candidate list and the validation split via `pctx.files` (EXT-8); pypdf text and Docling JSON via `pctx.converter` (EXT-14, cache only; a miss raises `ConversionMissing`); both chunk families; embed + upsert; BM25 per paper; evidence maps + coverage; calibration (retrieve + `pctx.reranker` on validation questions, no LLM); thresholds. All stored in the artifact; facts the prose needs travel in variant outputs (CR-L1 rejected).
  - `P/pipeline.py`: `retrieve(question, paper_id, family, mode)`, `answer_free_text`, `answer_cited(retry_on_error=…)`; one `ctx.stage(...)` per stage (EXT-11).
  - `P/variants.py`: 5 `FnVariant`s; output `QaOutput(context_ids, rerank_max: float | None, gated: bool, raw: str, answer: CitedAnswer | None, abstained: bool, retries: int, eval: dict, facts: IngestFacts)` where `IngestFacts` carries coverage, chunk counts, τ, τ_strict and the converter engine ids.
  - `P/judge.py`: the pinned Ragas answer metric (`FactualCorrectness` if `AnswerCorrectness` is legacy) through `ctx.chat_model("judge")`, inside `ctx.unmeasured()` (EXT-12), only for answered answerable samples. `GatewayEmbeddings` (EXT-22) only if that metric needs embeddings.
  - `P/__init__.py`: `LESSON = LessonModule(id="capstone-document-qa", roles={"generator","embedder","reranker","judge"}, dataset=SOURCE, default_sample=80, sample_seed=20261130, stratify=True, variants=…, score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, prepare_version="1", documents=documents)`.
- **Layer 3: Adapters** (framework): `PgVectorStore` (filtered exact search), `Bm25Index`, `GatewayEmbedder`, `GatewayReranker`, `DoclingServeConverter` + `PypdfTextExtractor` + `CachedConverter` (EXT-14), `HttpFiles(min_interval_s=3.0, user_agent=...)` for arXiv (EXT-5), `LiteLLMGateway` (structured output), `GatewayChatModel`, `GatewayEmbeddings` (EXT-22, conditional).
- **Layer 4: Entrypoints**: registry entry; `lab prepare|run|report|export capstone-document-qa`.

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/capstone_document_qa/{__init__,dataset,documents,evidence,thresholds,guardrails,prompts,prepare,pipeline,variants,judge,scoring,metrics,scenes,narrative}.py`; tests `lab/tests/lessons/capstone_document_qa/{test_dataset,test_evidence,test_thresholds,test_guardrails,test_scoring,test_build_lesson,test_replay}.py`; fixtures `lab/tests/fixtures/datasets/capstone-document-qa/{questions.parquet,paper_full_text.json,docling_paper.json,ATTRIBUTION.md}`, recorded results and cassettes (≤ 5 samples per variant).
- **Modify:** lessons registry, `lab/datasets.lock.toml` (parquet + PDF hashes), `lessons/capstone-document-qa.json` (export only), `lessons/catalog.json` (publish only).
- **Infra:** none beyond INF-2 (`--auto-truncate`) and INF-3 (shared).

## 10. Testing & Verification Strategy

- **Unit (Layer 1):** `test_a_question_is_unanswerable_only_when_every_annotator_says_so`; `test_mixed_answerability_questions_are_excluded`; `test_yes_no_reference_answers_become_sentences`; `test_evidence_maps_to_a_chunk_despite_inline_formula_placeholders` (real Qasper paragraph with `INLINEFORM0`); `test_float_selected_evidence_maps_by_caption`; `test_threshold_maximises_balanced_accuracy_and_prefers_lower_on_ties`; `test_strict_threshold_reaches_ninety_percent_unanswerable_recall`; `test_gate_abstains_below_threshold_without_calling_the_model`; `test_validator_rejects_unknown_citation_ids`; `test_validator_rejects_a_citation_that_shares_no_content_with_the_answer`; `test_refusal_detector_on_recorded_outputs`; `test_citation_accuracy_is_null_for_free_text_answers`; `test_abstaining_on_an_answerable_question_scores_zero_correctness`.
- **Lesson tests:** `build_lesson` on recorded results validates against the contract; claims hold on the fixture; offline replay with cassettes; no numeric literals in prose (grep test).
- **Integration:** `prepare` on one fixture paper with `FakeConverter` and `HashEmbedder`; pgvector filtered exact search (`pg` marker); `test_prepare_artifacts_do_not_depend_on_the_selection` (two selections, same artifact).
- **Live:** `lab doctor` → `lab datasets fetch capstone-document-qa` (≈ 4 min of polite arXiv fetches) → `make ocr-up` → `lab convert capstone-document-qa` → `make ocr-down` → probe (`--sample 6`; prepare runs here and reports coverage ≥ 85% and thresholds) → full run → `lab report` → `lab export` → `make contract-check`.

## 11. Change Requests

Lab framework (ids from `.planning/lab-extensions/spec.md`):
- **Blocking:**
  - EXT-1 (reasoning probe);
  - EXT-5 (arXiv PDFs as a second dataset; polite `HttpFiles`);
  - EXT-8 (`pctx.files`, `pctx.reranker`);
  - EXT-12 (`ctx.unmeasured` for the judge);
  - EXT-13 (exact filtered search);
  - EXT-14 (conversion port, cache, `lab convert`);
  - EXT-21 (`docs` and `eval` extras);
  - EXT-24 (OpenCode Go session header, quota stop).
- **Non-blocking:** EXT-9 (prepare spend in the estimate), EXT-11 (stage spans), EXT-18 (shared retrieval derivers), EXT-19 (`differs`, `fmt_diag`).
- **Conditional:** EXT-22, only if the pinned Ragas metric needs embeddings.
- **Old ids:**
  - CR-L1, CR-L8 and CR-L11: rejected (lab-extensions §2.1).
  - CR-L2 → EXT-11, CR-L3 → EXT-12, CR-L4 → EXT-22, CR-L5 → EXT-18.
  - CR-L6 and CR-L12 → EXT-14, CR-L7 → EXT-13.
  - CR-L13 → EXT-5 + EXT-8.

Infra: INF-2 (`--auto-truncate`) and INF-3 (Docling profile `ocr`, RapidOCR per decisions, unused here because OCR is off).

Contract: none. Schema v1 fits: 6 metrics, nulls for `citation_accuracy` on free-text steps, and these entity kinds: `document`, `processor`, `embedder`, `vector_db`, `search_index`, `retriever`, `reranker`, `guardrail`, `llm`, `validator`, `observability`, `evaluator`, `dataset`, `client`, `service`.

## 12. Resolved questions (wave 2 review)

- **Q1 arXiv PDFs vs Qasper `full_text`:** arXiv v1 PDFs through Docling, with the automatic fallback below 85% evidence coverage (decisions: "Capstone").
- **Q2 Prices:** Go list prices (decisions: "Cost metric"); n = 80 fits at ×1.5. If a probe shows higher cost, n = 60.
- **Q3 `chat-large`:** unused (decisions).
- **Q4 50/50 prevalence:** kept, and the tooltip and step 2 say it overstates real prevalence (decisions).
- **Q5 Fixture paper:** an implementation detail. Pick one of the 62 papers whose arXiv licence is CC BY and record its id in `ATTRIBUTION.md`.
- **Q6 Trace links:** `trace_url` null; the trace shape is a scene (decisions: "Trace links").

## 13. Decisions Taken (revisit candidates)

1. Qasper over ViDoRe v3 HR and MMLongBench-Doc: human-labelled unanswerable questions and evidence paragraphs (MMLongBench-Doc has no licence on its card; ViDoRe has no native unanswerable labels).
2. Unanimous labels only; 40/40 balanced sample from the 62 papers that hold an unanimous-unanswerable question, so answerable and unanswerable questions share documents.
3. Per-paper scoped retrieval ("chat with this document").
4. Gate on reranker confidence with thresholds tuned on the validation split, never on the test sample.
5. Citation validator with one retry, then abstain.
6. Steps 1–2 and 5/7/8 reuse measurements (5 variants for 8 steps).
7. Only the answer metric is judged (budget); faithfulness lives in `rag-hybrid-rerank`.
