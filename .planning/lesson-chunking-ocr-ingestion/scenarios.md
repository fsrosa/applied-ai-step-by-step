# Scenarios: Lesson `chunking-ocr-ingestion`

## Scenario 1: A reader sees ingestion choices change retrieval with the retriever held fixed
**Given:** `lessons/chunking-ocr-ingestion.json` exported from a live, clean run over the 9-document subset and 108 eligible queries.
**When:** the reader steps through the 8 steps.
**Then:** every chip shows a measured value on every step (no `—`), each step's scene shows the extraction and chunking path it measured, and the retriever (bge-m3, exact cosine, top-k) is identical across steps.

### Acceptance Criteria
- [ ] The file passes `make contract-check`; `placeholder == false`.
- [ ] Every step metric equals the cached measurement for its variant (E7), including `ingest_ms_per_page` from the variant's prepare report.
- [ ] Provenance lists `embedder = bge-m3`, the OCR and layout engines with versions (`role: ocr`, `role: layout`), and the dataset (URL, `CC-BY-4.0`, revision `e26c8647…`, subset text, sample size 108).
- [ ] `provenance.notes` states the Distribution Statement A of the underlying documents, the OCR threshold (200 characters), tokenizer, CPU model and thread count used for timings.

## Scenario 2: OCR runs only where the text layer is missing
**Given:** a PDF where some pages have fewer than 200 characters of text layer.
**When:** the OCR-fallback variant ingests it.
**Then:** only those pages are sent to OCR, the rest keep their native text, and the prepare report counts the OCR'd pages.

### Acceptance Criteria
- [ ] Unit test on the committed `AFD-091005-062.pdf` fixture and a synthetic low-text page.
- [ ] `pages_ocr` equals `pages_low_text` for the fallback variant; `pages_ocr` equals `pages_total` for the OCR-everything variant.
- [ ] Claims C2 and C3 hold on the real run, or the step prose is rewritten to the measured outcome.

## Scenario 3: The "scanned archive" tradeoff is measured
**Given:** the OCR-everything variant ran on the same 492 pages.
**When:** the reader opens the tradeoff step.
**Then:** ingest time per page is several times the fallback's, and the prose gives the measured OCR character error rate against the text layer on born-digital pages.

### Acceptance Criteria
- [ ] CER computed only on pages with ≥ 200 text-layer characters, on whitespace-normalised text, unit-tested.
- [ ] Ingestion timings were taken sequentially with one docling-serve worker; settings recorded in the run manifest.

## Scenario 4: Layout-aware chunks are comparable to fixed windows
**Given:** chunk boundaries differ between strategies.
**When:** recall is computed.
**Then:** relevance is judged per page (a chunk is relevant if any of its pages is relevant), recall is capped at 5 relevant pages, and context tokens are reported next to recall so larger chunks do not look free.

### Acceptance Criteria
- [ ] Every chunk records the set of pages it came from (character offsets for windows; Docling item provenance for sections); unit-tested on a window spanning two pages.
- [ ] Section chunks never contain page header/footer items; heading paths are present on every section chunk.
- [ ] Claims C5 and C6 hold, or the prose is revised.

## Scenario 5: Ingestion is reproducible without re-running OCR
**Given:** a completed `lab prepare chunking-ocr-ingestion` with the OCR container up.
**When:** the container is stopped and `lab run` / `lab export` execute.
**Then:** cached artifacts (page text, Docling JSON, chunks, prepare reports) are reused; no OCR call is attempted.

### Acceptance Criteria
- [ ] Artifact cache key includes variant params, dataset revision and docling-serve image tag.
- [ ] `lab run` with `DOCLING_URL` unset succeeds when artifacts exist and fails with a clear message when they do not.

## Scenario 6: Budget and offline development
**Given:** `--max-usd 0.50`.
**When:** the full lesson runs, and later when a contributor runs offline.
**Then:** total spend is around US$ 0.02 (embeddings only); offline replay uses cassettes for query embeddings and a recorded Docling JSON fixture.

### Acceptance Criteria
- [ ] `lab report` shows total spend ≤ US$ 0.05.
- [ ] Offline lesson tests pass with no network and no Docling container.
