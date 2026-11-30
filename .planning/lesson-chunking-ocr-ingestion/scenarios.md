# Scenarios: Lesson `chunking-ocr-ingestion`

## Scenario 1: A reader sees ingestion choices change retrieval with the retriever held fixed
**Given:** `lessons/chunking-ocr-ingestion.json` exported from a live, clean run over the extended subset (the 9-document base plus the documents added by the lock-time scanned-page rule) and all its eligible queries.
**When:** the reader steps through the 8 steps.
**Then:** every chip shows a measured value on every step (no `—`), each step's scene shows the extraction and chunking path it measured, and the retriever (qwen3-embedding-8b, exact cosine, top-k) is identical across steps.

### Acceptance Criteria
- [ ] The file passes `make contract-check`; `placeholder == false`.
- [ ] Every step metric equals the cached measurement for its variant (E7), including `ingest_ms_per_page`, which `score` copies from the variant's `IngestFacts` into every record.
- [ ] Provenance lists `embedder = qwen3-embedding-8b`, the converter engines with versions (`role: converter`, one entry per engine, EXT-14), and the dataset (URL, `CC-BY-4.0`, revision `e26c8647…`, subset text, sample size = eligible queries).
- [ ] `provenance.notes` states the Distribution Statement A of the underlying documents, the OCR threshold (200 characters), tokenizer, CPU model and thread count used for timings.

## Scenario 2: OCR runs only where the text layer is missing
**Given:** a PDF where some pages have fewer than 200 characters of text layer.
**When:** the OCR-fallback variant ingests it.
**Then:** only those pages are sent to OCR, the rest keep their native text, and the variant's `IngestFacts` count the OCR'd pages.

### Acceptance Criteria
- [ ] Unit test on the committed `AFD-091005-062.pdf` fixture and a synthetic low-text page.
- [ ] `pages_ocr` equals `pages_low_text` for the fallback variant; `pages_ocr` equals `pages_total` for the OCR-everything variant.
- [ ] Claims C2 and C3 hold on the real run, or the step prose is rewritten to the measured outcome.

## Scenario 3: The "scanned archive" tradeoff is measured
**Given:** the OCR-everything variant ran on the same pages as the fallback.
**When:** the reader opens the tradeoff step.
**Then:** ingest time per page is several times the fallback's, and the prose gives the measured OCR character error rate against the text layer on born-digital pages.

### Acceptance Criteria
- [ ] CER computed only on pages with ≥ 200 text-layer characters, on whitespace-normalised text, unit-tested.
- [ ] Ingestion timings were taken by `lab convert`, sequentially, with one docling-serve worker and Langfuse and TEI stopped (`make ocr-up`); settings recorded in `provenance.notes`.

## Scenario 4: Layout-aware chunks are comparable to fixed windows
**Given:** chunk boundaries differ between strategies.
**When:** recall is computed.
**Then:** relevance is judged per page (a chunk is relevant if any of its pages is relevant), recall is capped at 5 relevant pages, and context tokens are reported next to recall so larger chunks do not look free.

### Acceptance Criteria
- [ ] Every chunk records the set of pages it came from (character offsets for windows; Docling item provenance for sections); unit-tested on a window spanning two pages.
- [ ] Section chunks never contain page header/footer items; heading paths are present on every section chunk.
- [ ] Claims C5 and C6 hold, or the prose is revised.

## Scenario 5: Ingestion is reproducible without re-running OCR
**Given:** a completed `lab convert chunking-ocr-ingestion` with the `ocr` profile up.
**When:** `make ocr-down` restores Langfuse and TEI and `lab run` / `lab export` execute.
**Then:** cached conversions are reused; no Docling call is attempted.

### Acceptance Criteria
- [ ] Conversion cache key includes the engine id (docling-serve version and OCR engine), the PDF sha256 and the options hash (EXT-14).
- [ ] `lab run` with `DOCLING_URL` unset succeeds when conversions exist and fails with `ConversionMissing` naming `make ocr-up && lab convert chunking-ocr-ingestion` when they do not.

## Scenario 6: Budget and offline development
**Given:** `--max-usd 0.50`.
**When:** the full lesson runs, and later when a contributor runs offline.
**Then:** total spend is ≤ US$ 0.04 (embeddings only, index embedding included as `prepare` spend); offline replay uses cassettes for query embeddings and a recorded Docling JSON fixture.

### Acceptance Criteria
- [ ] `lab report` shows total spend ≤ US$ 0.06, and `lab estimate` shows a `prepare` line (EXT-9).
- [ ] Offline lesson tests pass with no network and no Docling container.

## Scenario 7: The scanned-page extension is deterministic
**Given:** the pinned qrels, queries, documents metadata and PDFs.
**When:** the subset rule in spec §2.1 runs.
**Then:** it returns the same document list as the constant in `dataset.py`, the total stays ≤ 900 pages, and the OCR step has more low-text relevant pages than the 19 of the base set.

### Acceptance Criteria
- [ ] `test_subset_extension_rule_reproduces_the_pinned_document_list` passes on the pinned files (skipped offline when they are absent; the constant is still checked against the fixture).
- [ ] If the OCR recall gain on the real run is inside the noise, the step 3 prose says so with `differs` (EXT-19).
