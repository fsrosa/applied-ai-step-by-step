# Narrative & Storyboard: `rag-hybrid-rerank`

Source of truth for `lab/src/lab/lessons/rag_hybrid_rerank/narrative.py` and `scenes.py`. Prose is final-quality; numbers are **never typed**: `{variant.metric}` is interpolated with `lab.authoring.fmt_metric(results, variant, metric)`; `{slice:variant.metric|rare}` / `|non_rare` is a mean over the variant's records filtered by the `has_rare_term` score (pure, in `slices.py`), formatted with `lesson_contract.authoring.format_value(value, results.metric(metric))`; `{dataset.*}` are facts computed by the loader (counts), not literals. "Hypothesis" lines are expectations for review only; they never reach the lesson JSON.

## Lesson metadata

- `id`: `rag-hybrid-rerank` · `title`: `RAG: naive to hybrid to rerank` (equals catalog title, rule C3)
- `summary`: "Vector search blurs exact biomedical terms. Add BM25, fuse rankings with RRF, rerank with a cross-encoder, and measure what each layer buys in recall, answer quality and latency."
- `level`: `intermediate` · `minutes`: 12
- `layout`: `{cols: 4, rows: 3}`
- `goals` (≤ 6):
  1. "Why pure vector search misses exact biomedical terms" → `lexical-gap`
  2. "BM25 as a complement to embeddings, not a replacement" → `bm25`
  3. "Fusing two rankings with Reciprocal Rank Fusion" → `hybrid-rrf`
  4. "Cross-encoder reranking and what it costs on CPU" → `rerank`
  5. "Choosing rerank depth from measurements" → `rerank-depth`

## Entity catalogue (ids persist across steps; kind never changes, rule L16)

| id | kind | label | sublabel (default) | col,row | enters at |
|---|---|---|---|---|---|
| `user` | client | Question | BioASQ test set | 0,1 | 1 |
| `app` | service | RAG service | Python | 1,1 | 1 |
| `retriever` | retriever | Retriever | (per step) | 2,1 | 1 |
| `embedder` | embedder | qwen3-embedding-8b | 1,024 dims | 2,0 | 1 |
| `vector` | vector_db | pgvector | `{dataset.corpus_size}` abstracts | 3,0 | 1 |
| `bm25` | search_index | BM25 | in-process | 3,2 | 3 |
| `reranker` | reranker | Cross-encoder | bge-reranker-base · CPU | 3,1 | 5 |
| `llm` | llm | LLM | via LiteLLM | 1,2 | 1 |
| `judge` | evaluator | Ragas judge | faithfulness + correctness | 0,2 | 1 |

Links (id = `<source>-<target>` unless noted; at most one per pair, rule L8):
`user-app` (arrow both), `app-retriever` (both), `retriever-embedder` (both, label "embed query"), `retriever-vector` (both, label "cosine top-k"), `retriever-bm25` (both, from step 3), `retriever-reranker` (both, from step 5), `app-llm` (both), `app-judge` (dashed, arrow end, label "offline eval").
Geometry check (`link_crosses_entity`, exact cell-centre segments): every link joins adjacent or diagonally adjacent cells. `retriever(2,1)` touches `embedder(2,0)`, `vector(3,0)` (diagonal, corner only), `reranker(3,1)` and `bm25(3,2)` (diagonal); `app(1,1)` touches `llm(1,2)` and `judge(0,2)` (diagonal). The earlier 5 × 3 layout put `embedder` at (3,0) on the `retriever(2,1)→vector(4,0)` segment, which the contract flags. Group `hybrid` (cols 2–3, rows 0–2) contains no non-member.

Flow conventions: built with `authoring.sequence(...)`; a list inside `sequence` plays concurrently (equal `order`). Payloads ≤ 120 chars, truncated with `lab.authoring.truncate_payload`, taken from real records via `example(...)`.

---

## Step 1 — `naive-vector` · chapter `problem` · measurement `vector_only`

- `short`: "Naive vector" · `title`: "Vector search alone: fluent answers on partial context"
- `body`:
  1. "A literature assistant answers biomedical questions such as *\"{example.question}\"* from `{dataset.corpus_size}` PubMed abstracts. The first version embeds the question with qwen3-embedding-8b, takes the 10 nearest abstracts by cosine similarity in pgvector, and sends the top 5 to the model."
  2. "It finds **{vector_only.recall_at_10}** of the relevant abstracts in its top 10, and the first relevant hit lands at MRR **{vector_only.mrr}**. The answers read well: faithfulness is {vector_only.faithfulness}. Against the BioASQ reference answers, answer correctness is **{vector_only.answer_correctness}**."
- `callout` (insight): "Faithfulness only says the answer matches the context it was given. It cannot see the abstracts retrieval never returned. That is why it is measured next to recall and answer correctness."
- `changes`: add "qwen3-embedding-8b embeddings, 1,024 dims" · add "pgvector exact cosine top-10" · add "Top 5 abstracts sent to the LLM"
- `code` (python, caption "Naive retrieval: one embedding, one nearest-neighbour query"):
  ```python
  async def retrieve(question: str, ctx: RunContext, k: int = 10) -> list[Passage]:
      [vector] = (await ctx.embedder.embed([question])).vectors
      rows = await db.fetch(
          "SELECT id, text FROM lab_rag_hybrid_rerank_passages "
          "ORDER BY embedding <=> $1 LIMIT $2",
          vector, k,
      )
      return [Passage(pmid=r["id"], text=r["text"]) for r in rows]

  context = "\n\n".join(f"[{i}] {p.text}" for i, p in enumerate(top10[:5], 1))
  answer = await ctx.chat("generator", render(question, context))
  ```
- `in_production`: []
- Scene: all catalogue entities except `bm25`, `reranker`. Statuses: `user, app, retriever, embedder, vector, llm` active; `judge` idle. Badges: `vector` → `recall@10 {vector_only.recall_at_10}` (info). `retriever.sublabel` = "vector top-10".
  Flows (`sequence`): `user→app` (request, label "question", payload = example question) · `app→retriever` · `retriever→embedder` (label "embed query") · `embedder→retriever` (response) · `retriever→vector` (label "cosine top-10") · `vector→retriever` (response, payload "PMID {example.top_pmid}: {excerpt}") · `retriever→app` (response, label "top 5 abstracts") · `app→llm` (request, label "question + 5 abstracts") · `llm→app` (response, payload = example answer excerpt) · [`app→user` (response), `app→judge` (event, label "score answer")].
  Groups: none.
- Hypothesis: recall@10 0.45–0.65; MRR 0.55–0.75; faithfulness 0.80–0.95; answer correctness 0.45–0.60. Retrieval p50 dominated by the embedding API round trip (150–400 ms).

## Step 2 — `lexical-gap` · chapter `problem` · measurement `vector_only`

- `short`: "Lexical gap" · `title`: "Where vectors miss: rare exact terms"
- `body`:
  1. "Split the questions by whether they contain a **rare term**: an identifier-shaped token that appears in at most 3 abstracts, such as a gene symbol, a drug name or an acronym. {slice:vector_only.share|rare} of the questions have one."
  2. "On those questions vector recall@10 is **{slice:vector_only.recall_at_10|rare}**, against {slice:vector_only.recall_at_10|non_rare} on the rest. A dense embedding places *\"{example_rare.term}\"* near related concepts. The question needs that exact string."
- `callout` (warning): "An average recall can look fine while a whole class of questions fails. Slice the eval set by query type before calling a retriever good enough."
- `changes`: update "Questions sliced by rare terms" · update "Same pipeline, same numbers"
- `code` (python, caption "A rare term is identifier-shaped and appears in few documents"):
  ```python
  RAW_TOKEN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
  IDENT = re.compile(r"\d|[A-Z].*[A-Z]|[A-Za-z0-9]-[A-Za-z0-9]")

  def rare_terms(question: str, df: Mapping[str, int], max_df: int = 3) -> list[str]:
      return [
          raw for raw in RAW_TOKEN.findall(question)
          if IDENT.search(raw) and df.get(raw.lower(), 0) <= max_df
      ]
  ```
- Scene: same as step 1. Changes: `vector.status` = warning, badges `recall@10 {vector_only.recall_at_10}` (info) + `rare: {slice:…|rare}` (warning). Single flow sequence for a **real rare-term question where `vector_only` missed every relevant abstract and `bm25_only` hit one** (cross-variant example chosen by a pure selector, seeded): `user→app` (payload question) · `app→retriever` · `retriever→vector` (label "cosine top-10") · `vector→retriever` (kind `error`, label "0 relevant in top 10").
- Hypothesis: 20–40% of questions have a rare term; vector recall on them 5–15 pp below non-rare.

## Step 3 — `bm25` · chapter `technique` · measurement `bm25_only`

- `short`: "BM25" · `title`: "BM25: score the exact terms"
- `body`:
  1. "BM25 ranks abstracts by term overlap, weighting each term by how rare it is in the corpus. It runs in-process over the same {dataset.corpus_size} abstracts: no model, no network call."
  2. "On rare-term questions BM25 reaches **{slice:bm25_only.recall_at_10|rare}** recall@10 against {slice:vector_only.recall_at_10|rare} for vectors. Overall it scores {bm25_only.recall_at_10} against {vector_only.recall_at_10}. The two retrievers fail on different questions. Retrieval p50 drops to {bm25_only.retrieval_p50_ms} because there is no embedding call."
- `callout` (tip): "In technical text, BM25 quality is mostly tokenization. Keep digits and inner hyphens so *IL-6* and *IL-2* stay different tokens."
- `changes`: add "BM25 index over the same abstracts" · remove "Vector search (this experiment only)" · update "No LLM call: retrieval measured alone"
- `code` (python, caption "In-process BM25 with an identifier-preserving tokenizer"):
  ```python
  TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")

  def bm25_tokens(text: str) -> list[str]:
      return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]

  index = BM25Okapi([bm25_tokens(p.text) for p in corpus], k1=1.2, b=0.75)

  def bm25_search(question: str, k: int = 10) -> list[int]:
      scores = index.get_scores(bm25_tokens(question))
      top = np.argsort(-scores)[:k]
      return [corpus[i].pmid for i in top]
  ```
- `in_production`: []
- Scene: `bm25` enters active with badge `recall@10 {bm25_only.recall_at_10}` (info). `embedder`, `vector` status muted; links `retriever-embedder`, `retriever-vector` style muted. `llm`, `judge` muted; `app-llm` muted. `retriever.sublabel` = "BM25 top-10".
  Flows: `user→app` · `app→retriever` · `retriever→bm25` (label "term match") · `bm25→retriever` (response, payload top hit excerpt for the step-2 question) · `retriever→app` (response).
- Hypothesis: overall BM25 recall within ±8 pp of vector; rare-term BM25 recall ≥ 10 pp above vector; retrieval p50 < 50 ms.

## Step 4 — `hybrid-rrf` · chapter `technique` · measurement `hybrid_rrf`

- `short`: "Hybrid + RRF" · `title`: "Hybrid retrieval: fuse both rankings by rank"
- `body`:
  1. "Run both retrievers concurrently, take the top 50 from each, and merge them with **Reciprocal Rank Fusion**: every abstract scores the sum of `1 / (60 + rank)` over the lists it appears in. RRF uses ranks only, so cosine similarities and BM25 scores never need to be calibrated against each other."
  2. "Recall@10 rises to **{hybrid_rrf.recall_at_10}** (vector alone: {vector_only.recall_at_10}; BM25 alone: {bm25_only.recall_at_10}), and to {slice:hybrid_rrf.recall_at_10|rare} on rare-term questions. Retrieval p50 is {hybrid_rrf.retrieval_p50_ms}: the BM25 leg finishes while the embedding call is still in flight."
- `callout` (insight): "RRF is the cheapest win in retrieval: no training, one parameter, and robust when one retriever is badly wrong for a given query."
- `changes`: add "Vector and BM25 legs run concurrently" · add "RRF fusion, k = 60, 50 per leg" · update "Recall@10 {vector_only.recall_at_10} to {hybrid_rrf.recall_at_10}" (≤ 80 chars after interpolation)
- `code` (python, caption "Reciprocal Rank Fusion in ten lines"):
  ```python
  def rrf(rankings: Sequence[Sequence[str]], k: int = 60, top_n: int = 10) -> list[str]:
      scores: dict[str, float] = defaultdict(float)
      best: dict[str, int] = {}
      for ranking in rankings:
          for rank, doc_id in enumerate(ranking, start=1):
              scores[doc_id] += 1.0 / (k + rank)
              best[doc_id] = min(best.get(doc_id, rank), rank)
      return sorted(scores, key=lambda d: (-scores[d], best[d], d))[:top_n]

  vector_ids, bm25_ids = await asyncio.gather(vector_search(q, 50), bm25_search_async(q, 50))
  top10 = rrf([vector_ids, bm25_ids])
  ```
- `in_production`:
  - "In enterprise search systems built on managed search services and on Postgres with pgvector, pure vector retrieval kept missing queries that contained part numbers, product codes and internal acronyms. Adding keyword search and fusing the two rankings with RRF was the cheapest recall gain available: no model to train and nothing to tune but `k`."
  - "Score-based blending (weighted sums of BM25 and cosine) looked attractive but drifted whenever the corpus or the embedding model changed. Rank-based fusion did not, which made it the safer default."
- Scene: `embedder`, `vector`, `bm25` active; `retriever.sublabel` = "RRF k=60"; badge on `retriever`: `recall@10 {hybrid_rrf.recall_at_10}` (good). Group `hybrid` "Hybrid retrieval" = {`retriever`, `embedder`, `vector`, `bm25`}. `llm`, `judge` muted.
  Flows: `user→app` · `app→retriever` · [`retriever→embedder` (label "embed query"), `retriever→bm25` (label "BM25 top-50")] · [`embedder→retriever` (response), `bm25→retriever` (response)] · `retriever→vector` (label "cosine top-50") · `vector→retriever` (response) · `retriever→app` (response, label "RRF top-10").
- Hypothesis: recall@10 +5–12 pp over the better single retriever; MRR +0.02–0.08; retrieval p50 ≈ vector p50 (+≤ 30 ms).

## Step 5 — `rerank` · chapter `technique` · measurement `hybrid_rerank`

- `short`: "Rerank" · `title`: "Rerank: read the question and the abstract together"
- `body`:
  1. "Fusion gets relevant abstracts into the top 30; it does not order them well. A **cross-encoder** (bge-reranker-base, self-hosted on CPU) reads each question–abstract pair jointly, scores it, and reorders the 30 candidates. Only the new top 5 reach the model."
  2. "MRR goes from {hybrid_rrf.mrr} to **{hybrid_rerank.mrr}**, recall@10 to {hybrid_rerank.recall_at_10}. With better context, answer correctness moves from {vector_only.answer_correctness} (naive) to **{hybrid_rerank.answer_correctness}**, and faithfulness reads {hybrid_rerank.faithfulness}. The price is retrieval latency: p50 {hybrid_rerank.retrieval_p50_ms}, end to end {hybrid_rerank.latency_p50_ms}."
- `callout` (tip): "Retrieve wide, rerank narrow. Bi-encoders and BM25 are for recall; the cross-encoder is for precision at the top of the list."
- `changes`: add "Cross-encoder rerank of the RRF top 30" · update "Top 5 after rerank sent to the LLM" · update "MRR {hybrid_rrf.mrr} to {hybrid_rerank.mrr}"
- `code` (python, caption "Rerank through the gateway's /rerank route"):
  ```python
  async def rerank(question: str, candidates: list[Passage], ctx: RunContext, top_n: int = 10):
      result = await ctx.reranker.rerank(
          question, [p.text for p in candidates], top_n=top_n,
      )
      return [candidates[item.index] for item in result.items]

  candidates = rrf([vector_ids, bm25_ids], top_n=30)
  top10 = await rerank(question, fetch(candidates), ctx)
  answer = await generate(question, top10[:5], ctx)
  ```
- `in_production`:
  - "Managed semantic rankers and self-hosted cross-encoders behaved the same way in production: large gains in the order of the first few results, near-zero gain in recall, and latency that grows linearly with the number of candidates. Teams that capped reranking at a few dozen candidates kept the ranking gains without a visible latency regression."
- Scene: `reranker` enters active with badge `MRR {hybrid_rerank.mrr}` (good); group `hybrid` gains `reranker`. `retriever.sublabel` = "RRF → rerank". `llm`, `judge` active; badge on `llm`: `correct {hybrid_rerank.answer_correctness}` (good).
  Flows: `user→app` · `app→retriever` · [`retriever→embedder`, `retriever→bm25`] · [`embedder→retriever`, `bm25→retriever`] · `retriever→vector` · `vector→retriever` · `retriever→reranker` (label "30 candidates", `duration_ms` = measured rerank call p50) · `reranker→retriever` (response, label "reordered") · `retriever→app` · `app→llm` (label "question + top 5") · `llm→app` (response, payload real answer excerpt) · [`app→user` (response), `app→judge` (event)].
- Hypothesis: MRR +0.05–0.15 over RRF; answer correctness +3–10 pp over naive; retrieval p50 +300–1,500 ms on CPU (30 pairs × ≤ 512 tokens).

## Step 6 — `rerank-depth` · chapter `tradeoff` · measurement `rerank_depth_100`

- `short`: "Rerank depth" · `title`: "Rerank 100 candidates? Latency grows, recall barely moves"
- `body`:
  1. "A cross-encoder pays one full forward pass per candidate, on every query. Reranking the top 100 instead of the top 30 takes retrieval p50 from {hybrid_rerank.retrieval_p50_ms} to **{rerank_depth_100.retrieval_p50_ms}**."
  2. "Recall@10 moves from {hybrid_rerank.recall_at_10} to {rerank_depth_100.recall_at_10}: for most questions the relevant abstracts were already in the top 30. On CPU, the extra depth adds latency to every query and recall to very few."
- `callout` (warning): "Reranker latency sits on the critical path of every request. Pick the depth from a recall-versus-depth measurement, not from intuition."
- `changes`: update "Rerank depth 30 to 100" · update "Retrieval p50 {hybrid_rerank.retrieval_p50_ms} to {rerank_depth_100.retrieval_p50_ms}"
- `code` (yaml, caption "Depth is configuration, measured per release"): params block of both variants (`candidates: 30` vs `candidates: 100`, `rrf_k: 60`, `k_retrieve: 10`).
- `in_production`:
  - "Rerank depth was one of the few retrieval settings worth re-measuring at every release. When candidate lists grew with the corpus, p95 latency regressed quietly long before anyone noticed a quality change."
- Scene: as step 5 but `reranker.status` = warning, badge `p50 {rerank_depth_100.retrieval_p50_ms}` (warning); `llm`, `judge` muted (retrieval-only measurement); flow `retriever→reranker` label "100 candidates" with `duration_ms` = measured rerank call p50 of this variant (site slows the token).
- Hypothesis: retrieval p50 ×2.5–3.5 vs depth 30; recall@10 +0–3 pp.

## Step 7 — `recap` · chapter `recap` · measurement `hybrid_rerank`

- `short`: "Recap" · `title`: "Recap: what each layer bought"
- `body`:
  1. "**BM25** recovers exact-term questions that embeddings blur. **RRF** combines both rankings without calibrating scores, raising recall@10 from {vector_only.recall_at_10} to {hybrid_rrf.recall_at_10}. A **cross-encoder** on the top 30 orders the list, taking MRR from {vector_only.mrr} to {hybrid_rerank.mrr}."
  2. "End to end, answer correctness went from {vector_only.answer_correctness} to {hybrid_rerank.answer_correctness}. The cost is latency, not money: cost per 1k questions is {vector_only.cost_per_1k_usd} vs {hybrid_rerank.cost_per_1k_usd}, while end-to-end p50 went from {vector_only.latency_p50_ms} to {hybrid_rerank.latency_p50_ms} because the reranker runs on CPU."
- `callout` (insight): "Measure retrieval and answers on the same questions. Recall told us which layer helped; answer correctness told us whether users would notice."
- `changes`: []
- Scene: final state of step 5 (same entities, links and group), all active, no warning statuses; flows identical to step 5.

---

## Narrative ↔ claims map

| Sentence | Claim |
|---|---|
| Step 2 "against … on the rest" | C1 |
| Step 3 "BM25 reaches … against … for vectors"; "p50 drops" | C2, C4 |
| Step 4 "Recall@10 rises to" | C3 |
| Step 5 "MRR goes from … to"; "The price is retrieval latency" | C5, C6 |
| Step 5/7 "answer correctness moves/went from … to" | C7 |
| Step 6 title and body | C8 |

If a claim fails on the real run, the corresponding sentence is rewritten to what was measured before export (E6 blocks otherwise).
