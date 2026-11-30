# Narrative & Storyboard: `capstone-document-qa`

Source of truth for `lab/src/lab/lessons/capstone_document_qa/narrative.py` and `scenes.py`. Numbers are interpolated, never typed: `{variant.metric}` via `lab.authoring.fmt_metric`; `{rate:variant.diagnostic}` = slice rate formatted as percent via `fmt_diag` (EXT-19); `{facts.x}` = a prepare fact (papers, coverage, τ, τ_strict) copied into variant outputs and read from records (CR-L1 rejected); `{example.*}` from a seeded selector over cached records (quotes ≤ 120 characters, with paper title and arXiv id). Hypotheses are for review only.

## Lesson metadata

- `id`: `capstone-document-qa` · `title`: `Capstone: document Q&A, end to end`
- `summary`: "Build a 'chat with this paper' assistant from PDF to cited answer: ingestion, hybrid retrieval, rerank, structured citations, abstention guardrails, evals and traces, each measured."
- `level`: `advanced` · `minutes`: 15
- `layout`: `{cols: 7, rows: 4}`
- `goals`:
  1. "Why a naive RAG answers questions the document cannot answer" → `confidently-wrong`
  2. "Structured answers with citations you can check" → `citations`
  3. "Abstention guardrails before and after the model" → `guardrails`
  4. "Coverage vs abstention: choosing a threshold" → `strict-gate`
  5. "Using evals and traces to find which stage failed" → `evals-traces`

## Entity catalogue (grid 7 × 4)

| id | kind | label | sublabel (default) | col,row | enters at |
|---|---|---|---|---|---|
| `papers` | document | Research papers | `{facts.papers}` arXiv PDFs | 0,0 | 1 |
| `parser` | processor | Parser | pypdf text layer (step 3: "Docling layout, OCR off") | 1,0 | 1 |
| `chunker` | processor | Chunker | fixed 400-token windows (step 3: "sections ≤ 450 tokens") | 2,0 | 1 |
| `embedder` | embedder | qwen3-embedding-8b | 1,024 dims | 3,0 | 1 |
| `bm25` | search_index | BM25 | per paper | 2,1 | 3 |
| `vector` | vector_db | pgvector | filtered by paper | 3,1 | 1 |
| `user` | client | Reader | asks about one paper | 0,2 | 1 |
| `app` | service | Q&A service | | 1,2 | 1 |
| `retriever` | retriever | Retriever | vector top-5 (step 3: "hybrid RRF top-30") | 2,2 | 1 |
| `reranker` | reranker | Reranker | bge-reranker-base · CPU | 3,2 | 3 |
| `gate` | guardrail | Confidence gate | rerank ≥ τ | 4,2 | 5 |
| `llm` | llm | DeepSeek V4.1 Flash | chat-small | 5,2 | 1 |
| `validator` | validator | Citation check | ids + overlap, 1 retry | 6,2 | 5 |
| `observability` | observability | Langfuse | trace per request | 1,3 | 7 |
| `judge` | evaluator | Judge | Ragas · GPT-6 Luna | 5,3 | 7 |
| `dataset` | dataset | Qasper test set | `{sample_size}` questions | 6,3 | 7 |

Sublabels quoted in parentheses are the step-3 values; every sublabel is ≤ 32 characters.

Links (all between adjacent or diagonal cells, except `retriever-llm` in steps 1–2 and `reranker-llm` in steps 3–4, which cross only cells that are empty in those steps, so `link_crosses_entity` stays silent):
- Ingestion: `papers-parser`, `parser-chunker`, `chunker-embedder`, `embedder-vector`, `chunker-bm25` (from 3).
- Query: `user-app` (both), `app-retriever` (both), `retriever-vector` (both), `retriever-bm25` (both, from 3).
- Generation: steps 1–2 `retriever-llm`; step 3–4 `retriever-reranker`, `reranker-llm` (crosses the empty `gate` cell); step 5+ `retriever-reranker`, `reranker-gate`, `gate-llm`, `llm-validator` (both), and `reranker-llm` is removed (one link per pair, no link through `gate`).
- Evals (step 7+): `app-observability` (dashed, label "spans"), `validator-judge` (dashed), `dataset-judge` (dashed, label "reference").

Groups: `ingest` "Ingestion" = {papers, parser, chunker, embedder}; `retrieval` "Retrieval" = {bm25, vector, retriever, reranker} (from 3; before that {vector, retriever}); `answer` "Guarded answer" = {gate, llm, validator} (from 5); `evals` "Evals" = {judge, dataset} (from 7).

Flow pattern: `user→app` request (payload: the example question), `app→retriever`, retrieval legs (`retriever→vector`, `retriever→bm25` concurrent from step 3 via a list inside `sequence`), responses back, `retriever→reranker` "30 candidates", `reranker→gate` "max score {example.rerank_max}", `gate→llm`, `llm→validator`, then the response walks back along the links (`validator→llm→…→app→user`) with the final answer as payload. Gated requests stop at the gate: the response walks `gate→reranker→retriever→app→user`, labelled "abstain (no LLM call)".

---

## Step 1 — `naive` · `problem` · measurement `naive_rag`

- `short`: "Naive RAG" · `title`: "The quickest paper Q&A prototype"
- `body`:
  1. "A reader opens an NLP paper and asks questions about it. The prototype extracts the PDF text layer, cuts it into 400-token windows, embeds them, and sends the 5 closest windows to DeepSeek V4.1 Flash with the question."
  2. "Across {sample_size} questions about {facts.papers} papers, half of which the paper actually answers, answer correctness on the answerable half is **{naive_rag.answer_correctness}**. Median latency is {naive_rag.latency_p50_ms} at {naive_rag.cost_per_1k_usd} per 1,000 requests."
- `callout` (info): "Questions come from Qasper: NLP practitioners read only a paper's title and abstract, asked what they wanted to know, and other experts answered from the full paper or marked the question unanswerable."
- `changes`: add "pypdf text layer" · add "Fixed 400-token windows" · add "Vector top-5 per paper" · add "Free-text answer"
- `code` (python, caption "The whole prototype"): ≤ 25 lines: `chunks = fixed_windows(pdf_text(pdf), 400)`, `hits = await store.search(embed(q), k=5, where={"paper_id": pid})`, `reply = await ctx.chat("generator", free_text_messages(q, hits))`.
- Scene: ingestion row + `user, app, retriever, vector, llm`, link `retriever-llm`. Badges: `llm` → `correct {naive_rag.answer_correctness}`.
- Hypothesis: answer correctness 0.35–0.55.

## Step 2 — `confidently-wrong` · `problem` · measurement `naive_rag`

- `short`: "Confidently wrong" · `title`: "It answers questions the paper cannot answer"
- `body`:
  1. "Half the questions have no answer in the paper; experts checked. Real users ask fewer of these, so the even split overstates how often it happens, but it makes the failure easy to measure. The prototype answers **{rate:naive_rag.answered_unanswerable}** of them anyway, and abstention accuracy is {naive_rag.abstention_accuracy}."
  2. "Example: *\"{example.unanswerable_question}\"* about *{example.paper_title}* gets *\"{example.naive_answer}\"*. There is no citation to check, and nothing in the response tells the reader it was guessed."
- `callout` (warning): "Retrieval always returns 5 chunks, even when none is relevant. A model handed 5 plausible chunks tends to produce a plausible answer."
- `changes`: update "Same run, unanswerable questions inspected"
- `code`: null
- Scene: as step 1; `llm.status` error, badge `guesses on {rate:naive_rag.answered_unanswerable}` (error; ≤ 24 characters at 100%); response flow kind `error`, payload the example naive answer.
- Hypothesis: 60–90% of unanswerable questions answered.

## Step 3 — `retrieval` · `technique` · measurement `hybrid_rerank`

- `short`: "Better retrieval" · `title`: "Section chunks, hybrid search and rerank"
- `body`:
  1. "Rebuild the front of the pipeline with what the earlier lessons measured: Docling turns each PDF into sections, chunks follow headings and carry their heading path, BM25 and vectors are fused with RRF, and a cross-encoder reranks 30 candidates down to 5."
  2. "Answer correctness moves from {naive_rag.answer_correctness} to **{hybrid_rerank.answer_correctness}**; the human-marked evidence is in the 5 chunks for {rate:hybrid_rerank.evidence_in_context} of answerable questions (naive: {rate:naive_rag.evidence_in_context}). Latency is {hybrid_rerank.latency_p50_ms}. Unanswerable questions still get answers: {rate:hybrid_rerank.answered_unanswerable}."
- `callout` (insight): "Better retrieval makes answers better when an answer exists. It does nothing about questions without one; that needs a decision, not a search."
- `changes`: update "Docling sections, ≤ 450 tokens" · add "BM25 + vector, RRF" · add "Rerank 30 → 5"
- Scene: `bm25`, `reranker` enter; links per catalogue; `parser.sublabel` "Docling layout, OCR off"; groups `retrieval`. Badges: `retriever` → `evidence {rate:hybrid_rerank.evidence_in_context}`.
- Hypothesis: correctness +5–15 pp; answered-unanswerable unchanged ±10 pp.

## Step 4 — `citations` · `technique` · measurement `cited_answers`

- `short`: "Citations" · `title`: "Structured answers that cite their sources"
- `body`:
  1. "Label the 5 chunks C1 to C5 and require a JSON answer: `answerable`, `answer`, `citations`. The model may now say the excerpts do not answer the question, and every answer points at the chunks it used."
  2. "Citation accuracy (at least one cited chunk contains the human-marked evidence, and no invented ids) is **{cited_answers.citation_accuracy}**. With an explicit way out, abstention accuracy moves from {hybrid_rerank.abstention_accuracy} to {cited_answers.abstention_accuracy}."
- `callout` (tip): "A citation is only useful if your code can check it. Ask for ids of excerpts you sent, not page numbers or titles the model has to remember."
- `changes`: add "JSON schema answer" · add "Citations C1–C5" · add "`answerable` flag"
- `code` (python, caption "The answer contract"):
  ```python
  class CitedAnswer(BaseModel):
      answerable: bool
      answer: str
      citations: list[Literal["C1", "C2", "C3", "C4", "C5"]]

  reply = await ctx.chat(
      "generator",
      cited_messages(question, chunks),
      response_format=CITED_ANSWER_FORMAT,  # json_schema, strict
  )
  answer = CitedAnswer.model_validate_json(reply.content)
  ```
- Scene: response payload becomes `{"answerable": true, "answer": "…", "citations": ["C2"]}` from a real record; `llm` badge `citations {cited_answers.citation_accuracy}`.
- Hypothesis: citation accuracy 0.6–0.85; abstention accuracy +10–25 pp.

## Step 5 — `guardrails` · `technique` · measurement `guarded`

- `short`: "Guardrails" · `title`: "Abstain before and after the model"
- `body`:
  1. "Two checks around the model. Before: if the reranker's best score is below τ = {facts.tau}, tuned on Qasper's validation split and never on these questions, abstain without calling the model. After: every citation must be one of C1–C5 and share content with the answer; on failure the model gets one retry with the error, then the service abstains."
  2. "The gate skips the model on {rate:guarded.gated} of requests. Abstention accuracy reaches **{guarded.abstention_accuracy}** (structured answers alone: {cited_answers.abstention_accuracy}), answers to unanswerable questions drop to {rate:guarded.answered_unanswerable}, and no returned answer has an invalid citation. Calls per request: {guarded.llm_calls_per_request}."
- `callout` (warning): "A guardrail that only says no is easy. Track what it refuses on questions you can answer: here {rate:guarded.abstained_answerable} of answerable questions."
- `changes`: add "Gate: rerank score below τ" · add "Citation validator, 1 retry" · update "Correctness {cited_answers.answer_correctness} → {guarded.answer_correctness}"
- `code` (python, caption "Gate and validator"): ≤ 30 lines: `if max(scores) < tau: return abstain(reason="low_confidence")`; loop of 2 attempts with `validate_citations` errors fed back; `return abstain(reason="invalid_citations")`.
- `in_production`:
  - "In production document Q&A, we tuned the abstention threshold on a labelled eval set with real unanswerable questions, and we re-tuned it every time the reranker or chunking changed. A threshold copied from another index is a guess."
  - "Citations were validated in code before any answer reached a user: ids had to exist, and the cited passage had to support the claim. A failed check meant one retry, then an honest 'I could not find this in the document'."
- Scene: `gate`, `validator` enter; group `answer`. Two flows: one answered example (validator `active`), one gated example (gate `warning`, abstain response walks back). Badges: `gate` → `skips {rate:guarded.gated}`; `validator` → `invalid ids {rate:guarded.invalid_citation}` (shown only when C5 holds).
- Hypothesis: abstention accuracy 0.75–0.9; answer correctness −0–8 pp vs cited.

## Step 6 — `strict-gate` · `tradeoff` · measurement `strict_gate`

- `short`: "Stricter gate" · `title`: "How much coverage will you trade for fewer wrong answers?"
- `body`:
  1. "Raise the gate to τ = {facts.tau_strict}, the lowest threshold that refused 90% of unanswerable questions on the validation split. Answers to unanswerable questions move from {rate:guarded.answered_unanswerable} to **{rate:strict_gate.answered_unanswerable}**."
  2. "The cost is coverage: refused answerable questions go from {rate:guarded.abstained_answerable} to **{rate:strict_gate.abstained_answerable}**, and answer correctness from {guarded.answer_correctness} to {strict_gate.answer_correctness}. Cost per 1,000 requests falls to {strict_gate.cost_per_1k_usd} because more requests never reach the model."
- `callout` (insight): "There is no correct threshold, only a correct owner. Product decides whether a wrong answer or a refusal is worse, and the eval set shows what each choice costs."
- `changes`: update "Gate τ {facts.tau} → {facts.tau_strict}"
- Scene: `gate.status` warning, sublabel `rerank ≥ {facts.tau_strict}`, badges `refuses {rate:strict_gate.abstained_answerable} answerable` (warning).
- Hypothesis: answered-unanswerable −5–15 pp; abstained-answerable +10–25 pp.

## Step 7 — `evals-traces` · `technique` · measurement `guarded`

- `short`: "Evals & traces" · `title`: "Find which stage failed"
- `body`:
  1. "Every request is traced in Langfuse with spans for retrieve, rerank, gate, generate and validate, and every run is scored against the Qasper labels: a judge model from another family grades answers, and code grades citations and abstentions."
  2. "Of the guarded pipeline's failures on answerable questions, **{rate:guarded.failure_retrieval}** had no evidence in the 5 chunks (a retrieval problem) and {rate:guarded.failure_generation} had the evidence but still answered badly or refused (a generation or threshold problem). Those two numbers say where the next week of work should go."
- `callout` (tip): "Keep the per-stage view. An overall accuracy number tells you something is wrong; a trace with retrieval and generation scored separately tells you what."
- `changes`: add "Trace per request, span per stage" · add "Judge + code-graded evals" · add "Failure attribution"
- `code` (python, caption "Attribute each failure to a stage"):
  ```python
  def failure_class(sample: PaperQuestion, out: QaOutput, correct: float | None,
                    evidence: frozenset[str]) -> str | None:
      if sample.stratum != "answerable":
          return None
      if not out.abstained and correct is not None and correct >= 0.5:
          return None
      if not evidence:
          return "unmapped"
      return "generation" if evidence & set(out.context_ids) else "retrieval"
  ```
- `in_production`:
  - "Traces were the cheapest debugging tool we had. Logging retrieved ids, rerank scores and the gate decision per request let us replay any bad answer and see whether search or the model was at fault."
- Scene: `observability`, `judge`, `dataset` enter; group `evals`; dashed links per catalogue; flows add `app→observability` (event, label "stage spans") and `validator→judge`, `dataset→judge` (event, label "score"). Badges: `judge` → `retrieval {rate:guarded.failure_retrieval}` / `generation {rate:guarded.failure_generation}`.
- Hypothesis: retrieval failures 30–60% of failures.

## Step 8 — `recap` · `recap` · measurement `guarded`

- `short`: "Recap" · `title`: "Recap: from prototype to an assistant you can trust"
- `body`:
  1. "Section-aware ingestion, hybrid search and rerank raised answer correctness from {naive_rag.answer_correctness} to {hybrid_rerank.answer_correctness}. Structured citations, a confidence gate and a citation validator raised abstention accuracy from {naive_rag.abstention_accuracy} to **{guarded.abstention_accuracy}**, with {guarded.citation_accuracy} citation accuracy and no invalid citations."
  2. "The final pipeline answers in {guarded.latency_p50_ms} (median) for {guarded.cost_per_1k_usd} per 1,000 requests. The threshold is a product decision, and evals plus traces show where the remaining failures come from."
- `callout` (insight): "Every component here earned its place with a measurement. Keep the eval set, and re-run it before changing any stage."
- Scene: final state of step 7, all statuses idle/active, no warnings.

---

## Narrative ↔ claims map

| Sentence | Claim |
|---|---|
| Step 2 "answers … of them anyway" (stated as majority only if C1) | C1 |
| Step 3 "Answer correctness moves from … to" (direction words only if C2) | C2 |
| Step 5 "Abstention accuracy reaches … (structured answers alone …)" | C3 |
| Step 5 "no returned answer has an invalid citation"; Step 8 "no invalid citations" | C5 |
| Step 6 both paragraphs | C4 |
| Step 8 "raised abstention accuracy from … to" | C6 |

Example selectors (seeded, pure over records): `example.unanswerable_question` = first unanswerable sample (sample order) answered by `naive_rag`; the gated example in step 5 = first unanswerable sample gated by `guarded`; the answered example = first answerable sample with citation accuracy 1 under `guarded`.
