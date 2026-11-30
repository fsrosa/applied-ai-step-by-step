---
state: draft
complexity: medium
ticket: N/A
branch: main
lesson_id: capstone-document-qa
---

# Specification: Lesson `capstone-document-qa` — Capstone: document Q&A, end to end

Inputs this plan conforms to: `AGENTS.md`, `~/.claude/skills/shared/constitution.md`, `.planning/decisions.md` (binding), `.planning/lesson-contract/spec.md` (implemented in `contract/src/lesson_contract/`), `.planning/lab/spec.md` (draft), `.planning/infra/spec.md` (draft). Where those drafts disagree with `decisions.md` (e.g. embedding model/dims), `decisions.md` wins: `embed` = `bge-m3`, 1024 dims.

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
- Answer correctness (Ragas), citation accuracy, abstention accuracy, latency p50, cost per 1k requests and LLM calls per request, all on the same 80 questions (40 answerable, 40 unanswerable).
- Fits the **US$ 0.50 per-lesson cap** including judge calls and embeddings (§6).
- Independent: own problem (research-paper Q&A), own dataset (Qasper). Not BioASQ (`rag-hybrid-rerank`), not ViDoRe Industrial (`chunking-ocr-ingestion`). Techniques are re-implemented through shared framework code (CR-L5, CR-L6), not by importing other lessons.

Non-goals: multi-document questions, conversation memory, OCR (papers are born-digital; Docling OCR stays off), fine-tuning, an agent loop, `chat-large` (budget; see Q3).

## 2. Dataset

| Field | Value |
|---|---|
| Name (provenance) | `Qasper (test split, unanimous-answerability subset)` |
| URL | https://huggingface.co/datasets/allenai/qasper |
| License | **CC-BY-4.0** (HF card metadata `license: cc-by-4.0`, verified 2026-11-30 via `https://huggingface.co/api/datasets/allenai/qasper`; matches the Qasper paper and AllenAI release page). Not gated. Annotations only; the papers are arXiv PDFs under their own licences (see "PDF source"). |
| Upstream | Dasigi et al., *A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers*, NAACL 2021. Questions written from title + abstract only, answered by NLP practitioners from the full paper, with evidence paragraphs and an explicit "unanswerable" label. |
| Revision pin | parquet conversion `refs/convert/parquet` @ `06806e4608976fc2fac0a090ac425d5b2b29caf4` (repo `main` @ `fdc9d82…`, script-based; the parquet branch is used so no dataset script runs). |
| Files (sha256 measured 2026-11-30) | `qasper/test/0000.parquet` `206d05a86672dc330a47de4ff95eb0042d5ce0c74a84885bc3d15c36ae67b86e` (416 papers); `qasper/validation/0000.parquet` `089781b91c337d348dd9e8b57cc8adc100ed2d9cab84a6127402bcccf1559222` (281 papers, calibration only). |
| `redistributable` | `True` for annotations (CC BY 4.0). PDFs are **not** committed or redistributed; fixtures use Qasper's `full_text` for one paper plus a recorded Docling JSON for a CC-BY arXiv paper chosen at implementation (Q5). |

**PDF source.** `https://arxiv.org/pdf/<paper_id>v1` (Qasper ids are arXiv ids). `v1` is pinned; the sha256 of every fetched PDF is written to `lab/datasets.lock.toml` by `lab datasets lock` and verified on every fetch. Fetching respects arXiv's API terms (one request every 3 s, descriptive User-Agent): ≈ 80 PDFs ≈ 4 minutes, once. Lesson pages quote at most 120 characters from any paper, with paper title and arXiv id.

Measured facts (2026-11-30, pinned parquet files):
- Test split: 79 questions where **every** annotator marked "unanswerable", spread over **62 papers**. The same 62 papers hold **141** questions where every annotator answered and every annotator gave evidence. Answer types of those 141 (first annotator): 86 extractive, 35 free-form, 20 yes/no.
- Papers in that set: median ≈ 2,300 words of body text (p10 1,330, p90 4,210); ≈ 10% of evidence items are `FLOAT SELECTED` (a table or figure caption).
- Validation split: 60 unanimous-unanswerable questions over 51 papers, 144 answerable-with-evidence in those papers.

**Subset (deterministic):**
- **Labels.** `answerable` = all annotators answered and all gave evidence; `unanswerable` = all annotators marked unanswerable. Mixed-label questions are excluded (no ambiguous ground truth).
- **Questions.** Candidates = the 79 + 141 questions from the 62 papers above. `stratify = True` on `stratum ∈ {answerable, unanswerable}`, round-robin seeded prefix sample (`sample_seed = 20261130`), **`default_sample = 80`** = 40 + 40. A 50/50 split makes plain accuracy equal to balanced accuracy and gives the abstention metric enough negatives; real traffic has fewer unanswerable questions (stated in the metric tooltip and Q4).
- **Corpus.** The PDFs of the papers that sampled questions refer to (≤ 62). Each question is asked **about its own paper**: retrieval is filtered by `paper_id` (vector `WHERE paper_id = $2`; one in-process BM25 index per paper). This is the "chat with this document" setting.
- **Calibration set** (prepare only, no LLM): 20 unanswerable + 20 answerable validation questions (seeded, round-robin over papers, ≤ 20 papers). Used only to choose the gate thresholds (§3), never scored.
- **Reference answers for the judge** (pure): first annotator's answer; yes/no → "Yes." / "No."; extractive → spans joined with "; "; free-form → text as is.
- **Evidence mapping** (pure, in `prepare`): an evidence paragraph maps to a chunk when ≥ 60% of its normalised tokens (lowercase, `INLINEFORM\d+`, `DISPLAYFORM\d+`, `FIGREF\d+`, `TABREF\d+`, `BIBREF\d+`, `SECREF\d+` removed) are contained in the chunk; `FLOAT SELECTED: <caption>` maps by caption match. Coverage (answerable questions with ≥ 1 mapped evidence item) is a prepare-report fact. **Fallback:** if coverage of the section-chunk variant is < 85%, ingestion switches to Qasper's `full_text` (same section chunker), the lesson says so in `provenance.notes`, and Docling is used for the naive/structured comparison only (decision recorded in §13).
- `DatasetInfo(name="Qasper (test split, unanimous-answerability subset)", url="https://huggingface.co/datasets/allenai/qasper", license="CC-BY-4.0", revision="06806e46…", subset="80 questions (40 answerable, 40 unanswerable) about 62 NLP papers; arXiv v1 PDFs", redistributable=True)`.

Records (`dataset.py`, frozen Pydantic): `PaperQuestion(id: str (question_id), stratum: Literal["answerable","unanswerable"], paper_id: str, question: str, reference_answer: str | None, evidence: tuple[str, ...], answer_type: Literal["extractive","free_form","yes_no","none"])`; `Paper(paper_id, title, pdf_sha256)`.

## 3. Variants (one per measured step)

Roles → aliases via `lab/config/models.toml`: `generator → chat-small` (`deepseek-v4.1-flash`), `embedder → embed` (`bge-m3`), `reranker → rerank` (TEI CPU `BAAI/bge-reranker-base`), `judge → judge` (`gpt-6-luna`). Docling (I-2) runs in `prepare` only.

| Variant id | Steps | Ingestion | Retrieval (per paper) | Answer | Guardrails |
|---|---|---|---|---|---|
| `naive_rag` | `naive`, `confidently-wrong` | pypdf text layer → fixed 400-token windows | vector top-5 | free text | none |
| `hybrid_rerank` | `retrieval` | Docling (OCR off) → section chunks ≤ 450 tokens with heading path | vector top-30 ∥ BM25 top-30 → RRF (`k=60`) top-30 → rerank → top-5 | free text (same prompt as naive) | none |
| `cited_answers` | `citations` | as `hybrid_rerank` | as `hybrid_rerank` | JSON `{answerable, answer, citations}`; chunks labelled `C1…C5` | none (invalid ids are scored as wrong) |
| `guarded` | `guardrails`, `evals-traces`, `recap` | as `hybrid_rerank` | as `hybrid_rerank` | as `cited_answers` | gate: abstain without an LLM call if max rerank score < τ; validator: ids must exist and each cited chunk must share ≥ 1 content token with the answer → one retry with the error, then abstain |
| `strict_gate` | `strict-gate` | as `hybrid_rerank` | as `hybrid_rerank` | as `cited_answers` | as `guarded`, threshold τ_strict |

Why 450 tokens: the reranker truncates at 512 tokens per (question, chunk) pair; 450 + question fits.

**Thresholds (computed in `prepare`, pure function of calibration scores, recorded in the prepare report):** gate score = max sigmoid rerank score over the 30 candidates. τ = the threshold that maximises balanced accuracy of "score ≥ τ ⇔ answerable" on the calibration set (ties → lower τ). τ_strict = the lowest threshold whose unanswerable recall on the calibration set is ≥ 0.90. If τ_strict == τ, the tradeoff step still runs; prose reports the measured difference only (claims C4 adapt, §5).

**Prompts** (`prompts.py`, versioned):
- Free text (naive, hybrid): "Answer the question about the paper using only the numbered excerpts. Answer in at most 3 sentences." No abstention instruction: the baseline is what most quick prototypes ship.
- Structured (cited, guarded, strict): "Answer using only the excerpts C1–C5. If they do not contain the answer, set `answerable` to false and leave `answer` empty. Cite the excerpts you used." JSON schema via the lab's structured-output path (lesson 1 pattern): `CitedAnswer(answerable: bool, answer: str, citations: list[Literal["C1",…,"C5"]])`. Schema enforcement is the gateway's `response_format: json_schema`; parse failures count as a failed sample (lab error accounting), not as abstentions.
- `max_tokens = 300`, `temperature = 0`.

**Free-text abstention detector** (`is_refusal`, pure regex, unit-tested on recorded outputs): "not (mentioned|stated|specified|provided|discussed)", "does not (say|mention|specify|provide|contain)", "no information", "cannot be determined", "unanswerable", "not enough information".

## 4. Metrics (`MetricDef`, declared order = chip order)

| id | label | format / precision / unit | better | description (tooltip, final text) | per-sample computation |
|---|---|---|---|---|---|
| `answer_correctness` | `Answer correctness` | percent / 0 / null | up | "Ragas answer correctness against the Qasper reference answer, on answerable questions. An abstention scores 0. Judged by an LLM from a different model family." | answerable only: abstained → 0; else Ragas score ∈ [0,1]; unanswerable → `None` (not in mean) |
| `citation_accuracy` | `Citation accuracy` | percent / 0 / null | up | "Share of answered, answerable questions whose citations are all valid excerpt ids and include at least one excerpt that contains the human-marked evidence. Measured only on steps that cite." | answerable ∧ answered ∧ evidence mapped: 1 if all ids ∈ {C1..C5} and ≥ 1 cited chunk ∈ mapped evidence chunks, else 0; otherwise `None`. Free-text variants: `None` for every sample → chip `—` |
| `abstention_accuracy` | `Abstention accuracy` | percent / 0 / null | up | "Share of questions where the assistant answered or abstained correctly: answer when the paper answers it, abstain when it does not. Half the questions are unanswerable, so this equals balanced accuracy." | `1 if abstained == (stratum == "unanswerable") else 0`; abstained = `is_refusal(text)` (free text) or `not answerable` / gate / validator abstain (structured) |
| `latency_p50_ms` | `Latency p50` | duration_ms / 0 / null | down | "Median time from question to final response, including retrieval, rerank, guardrails and retries. Excludes evaluation." | `wall_ms` (judge excluded, CR-L3) |
| `cost_per_1k_usd` | `Cost / 1k requests` | usd / 2 / null | down | "Model cost for 1,000 requests at the gateway's prices: query embedding, rerank and generation including retries. Excludes ingestion and evaluation." | `cost_per_1k(roles=("generator","embedder","reranker"))` |
| `llm_calls_per_request` | `LLM calls / request` | decimal / 2 / null | down | "Mean number of generation calls per request. The gate can skip the call (0); a failed citation check triggers one retry (2)." | count of `generator` calls in the sample |

Aggregators: `mean_score` for the first three (ignoring `None`), `latency_p(50)`, `cost_per_1k(...)`, `mean_score("llm_calls")`.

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

Same prose rule as the other lessons: when `lab report` flags overlapping paired CIs (CR-L11) for a compared pair, the sentence says "moved from X to Y" and the claim is dropped. Answer correctness of `guarded` vs `hybrid_rerank` is reported, not claimed (abstentions can lower it).

## 6. Cost estimate (OpenCode prices, verified 2026-11-30 at https://opencode.ai/docs/zen/)

Prices per 1M tokens: `deepseek-v4.1-flash` input **$0.12** / output **$0.48** (promotion; list $0.30 / $1.20); `gpt-6-luna` input **$0.10** / output **$0.50**; `bge-m3` **$0.01**. TEI rerank and Docling: $0 (local CPU).

Assumptions (replaced by provider `usage` after the probe): generation call ≈ 2,450 input (5 × 450 + 200 instructions/schema) and ≈ 130 output → **$0.00036** per call (promo), $0.00089 (list). Ragas `AnswerCorrectness` per judged answer ≈ 5,000 input / 460 output (statement extraction for answer and reference + classification, with few-shot prompts) → **$0.00073**. Judge runs only on answered, answerable samples.

| Item | Count | Promo | List |
|---|---|---|---|
| Ingestion embeddings: ≤ 62 papers × ≈ 3,500 tokens × 2 chunkings + calibration papers | ≈ 0.6 M tokens | $0.006 | $0.006 |
| Query embeddings: 80 × 5 variants (+ 40 calibration) | ≈ 15 k | < $0.001 | < $0.001 |
| Generation: 80 × 3 (naive, hybrid, cited) + guarded ≈ 70 (gated skip, retries add) + strict ≈ 60 | ≈ 370 calls | $0.135 | $0.33 |
| Ragas judge: answered answerable ≈ 40 + 40 + 35 + 30 + 20 | ≈ 165 | $0.12 | $0.12 |
| Ragas semantic-similarity embeddings | ≈ 30 k | < $0.001 | < $0.001 |
| Warmup | — | < $0.001 | < $0.001 |
| **Total (n = 80)** | | **≈ $0.26** | **≈ $0.46** |
| × `safety_factor 1.5` | | ≈ $0.39 ✓ | ≈ $0.69 ✗ → **n = 50** at list (≈ $0.29, ×1.5 ≈ $0.43 ✓) |

Probe plan: `lab run capstone-document-qa --sample 6` (3 + 3), `lab report`, then the full run at the n the guard allows. With prefix sampling, n = 50 is the first 50 of the n = 80 order, still 25 + 25. CIs at n = 80 are ±≈ 11 pp on 40-question halves; comparisons are paired.

## 7. Resources

- **Docling** (infra I-2, shared with `chunking-ocr-ingestion`): `docling-serve-cpu` with `do_ocr=false`, layout model on, `table_mode=fast`. ≈ 80 papers × ≈ 10 pages ≈ 800 pages; ≈ 1 s/page on CPU → ≈ 15 min, once, artifact-cached.
- **pgvector**: table `lab_capstone_document_qa_chunks` (`id text primary key` = `<variant_family>:<paper_id>:<n>`, `paper_id text`, `family text` (`fixed` | `section`), `text text`, `heading_path text`, `embedding vector(1024)`), index `(family, paper_id)`; exact cosine with filter (CR-L7). ≈ 62 papers × ≈ 15 chunks × 2 families ≈ 2k rows.
- **BM25**: in-process, one `Bm25Index` per paper over section chunks, shared tokenizer (CR-L5).
- **Reranker**: TEI `bge-reranker-base`, 30 docs per request (within TEI's default batch of 32; I-1 not needed here). Scores exposed via CR-L8.
- **Langfuse**: one trace per request with spans `retrieve`, `rerank`, `gate`, `generate`, `validate`, `evaluate` (lab tracing). The step 7 scene shows the trace shape; `trace_url` stays null unless a public Langfuse share exists (Q6).
- **Artifacts** (`lab/.cache/artifacts/capstone-document-qa/<prepare_version>-<revision>/`): PDFs (local only, not committed), pypdf text, Docling JSON, chunks per family, evidence maps, calibration scores, thresholds, prepare reports.
- No new container beyond I-2.

## 8. Layered Architecture Plan (Inside-Out)

`P/` = `lab/src/lab/lessons/capstone_document_qa/`, `R/` = `lab/src/lab/retrieval/` (CR-L5).

- **Layer 1: Derivers (pure)**
  - `R/chunking.py` (shared): `fixed_windows`, `section_chunks(items, max_tokens)` (heading path, tables whole up to cap).
  - `R/fusion.py`, `R/tokenize.py` (shared, from `rag-hybrid-rerank` CR-L5).
  - `P/dataset.py`: `label(answers) -> stratum | None`, `reference_answer(answer) -> str`, `parse(rows) -> list[PaperQuestion]`, `candidate_papers(questions)`.
  - `P/evidence.py`: `normalise(text)`, `maps_to(evidence, chunk) -> bool`, `evidence_chunks(question, chunks) -> frozenset[str]`, `coverage(...)`.
  - `P/thresholds.py`: `best_balanced_threshold(scores, labels)`, `strict_threshold(scores, labels, min_unanswerable_recall=0.9)`.
  - `P/guardrails.py`: `gate(rerank_scores, tau) -> bool`, `validate_citations(answer: CitedAnswer, context_ids, chunk_texts) -> list[str]` (error messages), `is_refusal(text)`.
  - `P/prompts.py`: `free_text_messages`, `cited_messages(question, chunks, error: str | None)`, `PROMPT_VERSION`.
  - `P/scoring.py`: `score(sample, output) -> Scores` (all §4 scores and diagnostics; judge score from `output.eval`).
  - `P/metrics.py`, `P/scenes.py`, `P/narrative.py` (`build_lesson`, `CLAIMS`).
- **Layer 2: Orchestration**
  - `P/prepare.py`: fetch + verify PDFs, pypdf extraction, Docling conversion (CR-L6), both chunk families, embed + upsert, BM25 per paper, evidence maps + coverage, calibration (retrieve + rerank only on validation questions), thresholds, prepare reports (CR-L1).
  - `P/pipeline.py`: `retrieve(question, paper_id, family, mode)`, `answer_free_text`, `answer_cited(retry_on_error=…)`; spans per stage (CR-L2).
  - `P/variants.py`: 5 `Variant`s; output `QaOutput(context_ids, rerank_max: float | None, gated: bool, raw: str, answer: CitedAnswer | None, abstained: bool, retries: int, eval: dict)`.
  - `P/judge.py`: Ragas `AnswerCorrectness` via judge role (CR-L3/L4), only for answered answerable samples.
  - `P/__init__.py`: `LESSON = LessonModule(id="capstone-document-qa", roles={"generator","embedder","reranker","judge"}, dataset=SOURCE, default_sample=80, sample_seed=20261130, stratify=True, variants=…, score=score, metrics=METRICS, build_lesson=build_lesson, claims=CLAIMS, prepare=prepare, prepare_version="1")`.
- **Layer 3: Adapters** (framework): `PgVectorStore` (filtered exact search), `Bm25Index`, `GatewayEmbedder`, `GatewayReranker`, `DoclingServeConverter` + `PdfTextExtractor` (CR-L6), `HttpFiles` with rate limit for arXiv (CR-L13), `LiteLLMGateway` (structured output), `GatewayChatModel`, `GatewayEmbeddings`.
- **Layer 4: Entrypoints**: registry entry; `lab prepare|run|report|export capstone-document-qa`.

## 9. Files Impacted

- **Create:** `lab/src/lab/lessons/capstone_document_qa/{__init__,dataset,evidence,thresholds,guardrails,prompts,prepare,pipeline,variants,judge,scoring,metrics,scenes,narrative}.py`; tests `lab/tests/lessons/capstone_document_qa/{test_dataset,test_evidence,test_thresholds,test_guardrails,test_scoring,test_build_lesson,test_replay}.py`; fixtures `lab/tests/fixtures/datasets/capstone-document-qa/{questions.parquet,paper_full_text.json,docling_paper.json,ATTRIBUTION.md}`, recorded results and cassettes (≤ 5 samples per variant).
- **Modify:** lessons registry, `lab/datasets.lock.toml` (parquet + PDF hashes), `lessons/capstone-document-qa.json` (export only), `lessons/catalog.json` (publish only).
- **Infra:** none beyond I-2 (shared).

## 10. Testing & Verification Strategy

- **Unit (Layer 1):** `test_a_question_is_unanswerable_only_when_every_annotator_says_so`; `test_mixed_answerability_questions_are_excluded`; `test_yes_no_reference_answers_become_sentences`; `test_evidence_maps_to_a_chunk_despite_inline_formula_placeholders` (real Qasper paragraph with `INLINEFORM0`); `test_float_selected_evidence_maps_by_caption`; `test_threshold_maximises_balanced_accuracy_and_prefers_lower_on_ties`; `test_strict_threshold_reaches_ninety_percent_unanswerable_recall`; `test_gate_abstains_below_threshold_without_calling_the_model`; `test_validator_rejects_unknown_citation_ids`; `test_validator_rejects_a_citation_that_shares_no_content_with_the_answer`; `test_refusal_detector_on_recorded_outputs`; `test_citation_accuracy_is_null_for_free_text_answers`; `test_abstaining_on_an_answerable_question_scores_zero_correctness`.
- **Lesson tests:** `build_lesson` on recorded results validates against the contract; claims hold on the fixture; offline replay with cassettes; no numeric literals in prose (grep test).
- **Integration:** `prepare` on one fixture paper with `FakeConverter` and `HashEmbedder`; pgvector filtered search (`pg` marker).
- **Live:** `lab doctor` → `make ocr-up` → `lab prepare capstone-document-qa` (check evidence coverage ≥ 85% and thresholds) → probe → full run → `lab report` → `lab export` → `make contract-check`.

## 11. Change Requests

Lab framework (shared numbering with the other two lesson plans):
- **CR-L1** variant-scoped `prepare` + `PrepareReport` facts (thresholds, coverage, pages) interpolable in prose.
- **CR-L2** stage spans (`retrieve`, `rerank`, `gate`, `generate`, `validate`) on `SampleRecord` and in Langfuse.
- **CR-L3** evaluation stage outside `wall_ms`; must allow skipping per sample (unanswerable / abstained).
- **CR-L4** `GatewayEmbeddings` for Ragas.
- **CR-L5** shared `lab/src/lab/retrieval/` (chunking, fusion, tokenize).
- **CR-L6** `DocumentConverter` port + Docling adapter + `PdfTextExtractor`.
- **CR-L7** exact vector search **with metadata filter** (`search(query, k, where={"paper_id": …, "family": …})`).
- **CR-L8** rerank scores exposed (gate needs them).
- **CR-L11** paired deltas in `lab report`.
- **CR-L12** `static_models` in provenance (Docling layout model, pypdf version).
- **CR-L13 (new)** prepare-time access to a second split of the same locked dataset (calibration) and rate-limited, hash-verified HTTP fetch of per-item files (arXiv PDFs) recorded in `datasets.lock.toml`.

Contract: none (schema v1 fits: 6 metrics, nulls for `citation_accuracy` on free-text steps, kinds `document, processor, embedder, vector_db, search_index, retriever, reranker, guardrail, llm, validator, observability, evaluator, dataset, client, service`).

## 12. Open Questions

- **Q1 arXiv PDFs vs Qasper `full_text`:** default is arXiv v1 PDFs through Docling (the real ingestion problem), with automatic fallback below 85% evidence coverage. Accept, or start from `full_text` to remove the arXiv dependency?
- **Q2 List vs promo price:** at list prices the guard forces n = 50. Same decision as `rag-hybrid-rerank` Q2.
- **Q3 `chat-large`:** not used (a large-model variant on 80 questions would roughly double cost). Add a recap-only comparison at n = 20, or leave the model choice to lesson 1?
- **Q4 50/50 prevalence:** balanced sampling makes abstention accuracy readable but overstates how often real users ask unanswerable questions. Keep, and say so in the tooltip (proposed)?
- **Q5 Fixtures:** which CC-BY arXiv paper to record as the Docling fixture (must be one of the 62 papers with a CC-BY licence on arXiv).
- **Q6 Trace links:** Langfuse runs locally, so `trace_url` cannot be public. Leave null and show the trace as a scene, or export a sanitised trace JSON next to the lesson (would need a contract field)?

## 13. Decisions Taken (revisit candidates)

1. Qasper over ViDoRe v3 HR and MMLongBench-Doc: human-labelled unanswerable questions and evidence paragraphs (MMLongBench-Doc has no licence on its card; ViDoRe has no native unanswerable labels).
2. Unanimous labels only; 40/40 balanced sample from the 62 papers that hold an unanimous-unanswerable question, so answerable and unanswerable questions share documents.
3. Per-paper scoped retrieval ("chat with this document").
4. Gate on reranker confidence with thresholds tuned on the validation split, never on the test sample.
5. Citation validator with one retry, then abstain.
6. Steps 1–2 and 5/7/8 reuse measurements (5 variants for 8 steps).
7. Only `AnswerCorrectness` is judged (budget); faithfulness lives in `rag-hybrid-rerank`.
