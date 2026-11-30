# Scenarios: Lesson `capstone-document-qa`

## Scenario 1: A reader follows the pipeline from prototype to guarded assistant
**Given:** `lessons/capstone-document-qa.json` exported from a live, clean run on the 80-question (40/40) Qasper sample.
**When:** the reader steps through the 8 steps.
**Then:** each step's chips show measured values; `citation_accuracy` shows `—` on the free-text steps (1–3); every number in the prose comes from the run's records (prepare facts travel in variant outputs).

### Acceptance Criteria
- [ ] Passes `make contract-check`; `placeholder == false`.
- [ ] E7: every step metric equals the cached measurement for its variant; slice rates and prepare facts are interpolated, not typed.
- [ ] Provenance: generator, embedder, reranker, judge (aliases + upstream names), the converter engines with versions (`role: converter`, EXT-14), Qasper URL, `CC-BY-4.0`, parquet revision `06806e46…`, subset text, sample size. `provenance.notes` states the 50/50 prevalence, arXiv v1 sourcing, pricing version ("costs at OpenCode Go list prices"), the Ragas metric and version, and whether the `full_text` fallback was used.

## Scenario 2: The naive pipeline answers an unanswerable question
**Given:** an unanimous-unanswerable Qasper question about a paper in the corpus.
**When:** `naive_rag` runs it.
**Then:** the free-text answer is not a refusal, the sample scores 0 on abstention accuracy, and step 2 shows it as the example.

### Acceptance Criteria
- [ ] `is_refusal` unit-tested on recorded outputs (refusals and non-refusals).
- [ ] Claim C1 holds on the live run or step 2's prose is revised.

## Scenario 3: The gate abstains without calling the model
**Given:** a question whose best rerank score is below τ.
**When:** `guarded` runs it.
**Then:** the response is an abstention, no generator call is recorded, `llm_calls` = 0, and the latency excludes generation.

### Acceptance Criteria
- [ ] τ and τ_strict come from the validation calibration set only (unit test: thresholds are a pure function of calibration scores; test sample ids never enter calibration).
- [ ] Gated samples have zero generator cost in the `SampleRecord`.

## Scenario 4: An invalid citation is retried, then refused
**Given:** a model reply citing `C7`, or citing a chunk that shares no content with the answer.
**When:** the validator runs.
**Then:** the model is called once more with the error; if the second reply also fails, the service abstains with reason `invalid_citations`.

### Acceptance Criteria
- [ ] Unit tests for both failure types; replay test with a cassette containing a retry.
- [ ] Claim C5 (no returned answer with invalid ids) holds.

## Scenario 5: Citation accuracy is computed against human evidence
**Given:** answered, answerable samples with mapped evidence.
**When:** scoring runs.
**Then:** a sample scores 1 only if all cited ids are valid and at least one cited chunk contains a mapped evidence paragraph; samples without mapped evidence are excluded and counted.

### Acceptance Criteria
- [ ] Evidence mapping coverage ≥ 85% for the section family (`facts.coverage` in variant outputs), else the `full_text` fallback is used and recorded.
- [ ] Unit tests with real Qasper paragraphs containing `INLINEFORM`/`BIBREF` placeholders and a `FLOAT SELECTED` caption.

## Scenario 6: Failures are attributed to a stage
**Given:** the guarded run's answerable failures (Ragas < 0.5 or abstained).
**When:** the evals step is built.
**Then:** each failure is classified as retrieval, generation or unmapped, and the shares appear in step 7.

### Acceptance Criteria
- [ ] `failure_class` unit-tested; shares sum to 100% over failures.
- [ ] Langfuse traces for the run contain the 5 stage spans from `ctx.stage` (EXT-11; spot-check one gated and one retried request), and no judge time is in `wall_ms` (EXT-12).

## Scenario 7: The run stays inside the budget
**Given:** `--max-usd 0.50` and the pricing table.
**When:** `lab estimate` and `lab run` execute.
**Then:** the estimate × 1.5 (≈ $0.44 at Go list prices) is under the cap at n = 80, or n shrinks to 60, and actual spend is reported by `lab report`.

### Acceptance Criteria
- [ ] Probe run (n = 6) recorded; per-call and per-judge costs compared with §6 before the full run.
- [ ] Offline replay (`--offline --sample 5`) passes with cassettes and no network, Docling or arXiv access.

## Scenario 8: Prepared artifacts do not depend on the selection
**Given:** two runs with `--sample 6` and `--sample 80`.
**When:** `prepare` runs for each.
**Then:** both read the same artifact: all 62 papers are ingested and the calibration set comes from the validation split, whatever was selected (EXT-8 rule).

### Acceptance Criteria
- [ ] `test_prepare_artifacts_do_not_depend_on_the_selection` passes.
- [ ] A missing conversion raises `ConversionMissing` naming `make ocr-up && lab convert capstone-document-qa` (EXT-14).
