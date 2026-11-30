# Scenarios: Lesson `rag-hybrid-rerank`

## Scenario 1: A reader steps from naive vector search to the final pipeline
**Given:** `lessons/rag-hybrid-rerank.json` exported from a live, clean, complete lab run and published as `ready`.
**When:** the reader opens the lesson and steps through all 7 steps.
**Then:** every chip shows a measured value or `—`, the chapters read problem, problem, technique, technique, technique, tradeoff, recap, and each step's scene animates the retrieval path it measured (vector only, BM25 only, both legs in parallel, rerank).

### Acceptance Criteria
- [ ] The lesson file passes `make contract-check` (all L/C/X rules) and `provenance.placeholder == false`.
- [ ] Every non-null step metric equals the cached measurement for its variant (lab export E7 passes).
- [ ] Provenance lists `generator = deepseek-v4.1-flash`, `embedder = qwen3-embedding-8b`, `reranker = BAAI/bge-reranker-base` (upstream ids from the gateway), `judge = gpt-6-luna`, and the dataset with URL, `CC-BY-2.5`, revision `8a845907…`, subset text and sample size.
- [ ] `provenance.notes` states: corpus construction (6,081 relevant abstracts), sample size and seed, pricing table version (OpenCode Go list prices), exact search, rerank depth, Ragas version.

## Scenario 2: Retrieval-only steps are honest about what they did not measure
**Given:** the BM25, hybrid RRF and rerank-depth steps run retrieval without generating answers.
**When:** the reader views those steps.
**Then:** faithfulness, answer correctness, end-to-end latency and cost show `—`, recall/MRR/retrieval latency show measured values, and the metric tooltips say generation metrics are measured only on answering steps.

### Acceptance Criteria
- [ ] The `null` values come from the aggregator (no generator calls in those variants), not from editing the built lesson.
- [ ] No delta is shown between a `null` and a measured value (site replay semantics §5.3).

## Scenario 3: The lexical gap is shown with a real question, not an anecdote
**Given:** the measured sample contains at least one rare-term question where vector search returned no relevant abstract in its top 10 and BM25 returned at least one.
**When:** the reader opens the "Lexical gap" step.
**Then:** the scene shows that question's text and the failed vector lookup, and the prose gives the measured rare-term share and the two slice recalls.

### Acceptance Criteria
- [ ] The example is selected by a seeded pure selector over cached records; changing the cache changes the example deterministically.
- [ ] Claims C1 and C2 hold; if not, the step prose is rewritten to the measured outcome before export.
- [ ] The rare-term rule is unit-tested on real BioASQ questions (gene symbols, interleukins, drug names, plain-English questions).

## Scenario 4: Fusion and rerank improvements are measured on the same questions
**Given:** all five variants ran on the same seeded question sample.
**When:** `lab report rag-hybrid-rerank` runs.
**Then:** it prints per-variant metrics with confidence intervals and flags adjacent steps whose difference is within noise; claims C3, C5, C6 and C7 hold or the prose is revised.

### Acceptance Criteria
- [ ] Every variant's `Measurement.sample_size` is identical.
- [ ] Rerank never changes recall@10 by more than the candidate list allows (rerank reorders the same 30 candidates; unit-tested invariant: top-10 after rerank ⊆ RRF top-30).
- [ ] Retrieval latency includes the embedding call, both search legs, fusion and rerank, and excludes the Ragas evaluation.

## Scenario 5: The rerank-depth tradeoff is measured, not argued
**Given:** depth-30 and depth-100 variants ran on the same questions on the same TEI CPU container.
**When:** the reader views the tradeoff step.
**Then:** retrieval p50 for depth 100 is clearly higher and recall@10 barely changes (claim C8), and the scene's rerank token visibly takes longer (measured `duration_ms`).

### Acceptance Criteria
- [ ] TEI accepted 100 documents in one request (infra INF-2, `--max-client-batch-size 128`), and no pair failed on length (`--auto-truncate`).
- [ ] The run config records TEI image tag, model id and lab concurrency, since CPU latency depends on them.

## Scenario 6: The lesson stays within budget
**Given:** `--max-usd 0.50` and current OpenCode prices in `lab/config/pricing.toml`.
**When:** the full run executes (including corpus indexing and Ragas judging).
**Then:** the pre-run estimate (× 1.5) is under US$ 0.50, actual spend is reported by `lab report`, and the run aborts before exceeding the cap.

### Acceptance Criteria
- [ ] Probe run (`--sample 5`) completed and its measured per-answer judge cost recorded before choosing the final `n`.
- [ ] Actual total spend for the lesson (indexing + generation + judge) ≤ US$ 0.50, shown by `lab report`.
- [ ] Judge cost appears in diagnostics and is excluded from `cost_per_1k_usd`.

## Scenario 7: The lesson works offline for contributors
**Given:** no API key and no network.
**When:** a contributor runs `lab run rag-hybrid-rerank --offline --sample 5` and the lesson tests.
**Then:** cassettes replay every model call (embeddings, rerank, generation, judge), the built lesson validates, and the export is marked as a placeholder.

### Acceptance Criteria
- [ ] Cassettes cover ≤ 5 samples per variant (decisions.md) and include judge calls.
- [ ] The committed BioASQ fixture subset has an `ATTRIBUTION.md` (name, URL, CC BY 2.5, revision).
