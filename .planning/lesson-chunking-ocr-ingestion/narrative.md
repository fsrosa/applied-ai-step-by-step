# Narrative & Storyboard: `chunking-ocr-ingestion`

Source of truth for `lab/src/lab/lessons/chunking_ocr_ingestion/narrative.py` and `scenes.py`. Numbers are interpolated, never typed: `{variant.metric}` via `lab.authoring.fmt_metric(results, variant, metric)`; `{facts:variant.fact}` is an ingestion fact the variant's `prepare` computed and `score` copied into every record (constant per variant), formatted with `lab.authoring.fmt_diag` (EXT-19) as an integer with thousands separators, a percent or a decimal; `{facts.docs}` / `{facts.pages_total}` are the same facts, identical for every variant; `{example.*}` from a seeded selector over cached records. Hypotheses are for review only.

## Lesson metadata

- `id`: `chunking-ocr-ingestion` · `title`: `Chunking and document ingestion with OCR`
- `summary`: "Turn aircraft maintenance manuals into searchable chunks: text layer, OCR fallback, structure-aware chunking, and what each choice does to retrieval recall and ingestion time."
- `level`: `intermediate` · `minutes`: 12
- `layout`: `{cols: 6, rows: 3}`
- `goals`:
  1. "Why ingestion, not the embedding model, caps retrieval quality" → `blind-spots`
  2. "When to OCR: per-page fallback vs every page" → `ocr-fallback`
  3. "Structure-aware chunking from a layout model" → `layout-aware`
  4. "Chunk size as a trade between recall and context cost" → `chunk-size`

## Entity catalogue

| id | kind | label | sublabel (default) | col,row | enters at |
|---|---|---|---|---|---|
| `pdfs` | document | Technical orders | `{facts.docs}` PDFs · `{facts.pages_total}` pages | 0,1 | 1 |
| `parser` | processor | Text extraction | (per step) | 1,1 | 1 |
| `ocr` | ocr | OCR | RapidOCR · CPU | 1,0 | 3 |
| `chunker` | processor | Chunker | (per step) | 2,1 | 1 |
| `embedder` | embedder | qwen3-embedding-8b | 1,024 dims | 3,0 | 1 |
| `vector` | vector_db | pgvector | `{facts:variant.chunks}` chunks | 4,1 | 1 |
| `retriever` | retriever | Top-k search | exact cosine | 5,1 | 1 |
| `question` | client | Question | maintenance crew | 5,0 | 1 |
| `qrels` | evaluator | Relevant pages | human-verified | 5,2 | 1 |

Links: `pdfs-parser`, `parser-ocr` (dashed, arrow both, label "< 200 chars", from step 3), `parser-chunker`, `chunker-embedder`, `embedder-vector`, `vector-retriever` (both), `question-retriever` (both), `retriever-qrels` (dashed, label "score pages").
Groups: `ingest` "Ingestion (offline)" = {`pdfs`, `parser`, `ocr`*, `chunker`, `embedder`} (*from step 3); `query` "Query time" = {`question`, `retriever`, `qrels`}. `vector` is shared and ungrouped.
Geometry: all links join adjacent or diagonal-adjacent cells; no link crosses a third entity.

Flow pattern per step (`sequence`): ingestion beats as `event` flows (`pdfs→parser` label "`{facts.pages_total}` pages", `parser→chunker`, `chunker→embedder` label "`{facts:v.chunks}` chunks", `embedder→vector`), then the query beats (`question→retriever` request with the example query as payload, `retriever→vector` label "embed + top-5", `vector→retriever` response with the top chunk excerpt as payload, `retriever→qrels` event labelled with the measured hit, e.g. "hit: p. 34" or "miss").

---

## Step 1 — `text-layer` · `problem` · measurement `text_layer_fixed`

- `short`: "Text layer" · `title`: "Fixed windows over the PDF text layer"
- `body`:
  1. "A maintenance crew asks *\"{example.query}\"* across {facts.docs} Air Force technical orders, {facts.pages_total} pages in total. The quickest pipeline reads each PDF's embedded text layer, cuts it into 400-token windows, embeds them with qwen3-embedding-8b and returns the top 5."
  2. "Recall@5 against the human-verified relevant pages is **{text_layer_fixed.recall_at_5}**, MRR {text_layer_fixed.mrr}. Ingestion is cheap at {text_layer_fixed.ingest_ms_per_page} per page, and each query hands {text_layer_fixed.context_tokens} tokens of context to whatever reads it next."
- `callout` (insight): "The retriever can only find text that ingestion extracted, and only in the pieces ingestion cut. Most retrieval quality is decided before the first embedding call."
- `changes`: add "pypdf text layer per page" · add "Fixed 400-token windows" · add "qwen3-embedding-8b + pgvector, top 5"
- `code` (python, caption "Fixed windows: simple, fast, structure-blind"):
  ```python
  def fixed_windows(pages: list[PageText], max_tokens: int, count: Counter) -> list[Chunk]:
      chunks, buf, buf_pages = [], [], set()
      for page in pages:
          for token in tokenize(page.text):
              buf.append(token)
              buf_pages.add(page.ref)
              if len(buf) == max_tokens:
                  chunks.append(Chunk.of(buf, buf_pages))
                  buf, buf_pages = [], set()
      if buf:
          chunks.append(Chunk.of(buf, buf_pages))
      return chunks
  ```
- Scene: all entities except `ocr`. Statuses active along the path. `parser.sublabel` "pypdf text layer"; `chunker.sublabel` "fixed 400 tokens". Badges: `retriever` → `recall@5 {text_layer_fixed.recall_at_5}` (info).
- Hypothesis: recall@5 0.35–0.55; ingest 10–40 ms/page.

## Step 2 — `blind-spots` · `problem` · measurement `text_layer_fixed`

- `short`: "Blind spots" · `title`: "What the text layer and fixed windows miss"
- `body`:
  1. "**{facts:text_layer_fixed.pages_low_text}** of {facts.pages_total} pages have fewer than 200 characters in their text layer: diagrams, scanned inserts, tables stored as images. Only **{text_layer_fixed.gold_pages_indexed}** of the relevant pages contribute any text to the index."
  2. "The text that is extracted has two more problems. Running headers repeat on every page and end up in {facts:text_layer_fixed.header_chunk_share} of the chunks, and 400-token windows cut numbered procedures mid-step, so one instruction lands in two chunks with no heading to say what it belongs to."
- `callout` (warning): "\"Born-digital\" is a per-page property, not a per-document one. Real manuals mix generated text, scanned pages and images of tables in the same file."
- `changes`: update "Same pipeline, ingestion inspected" · add "Pages under 200 characters flagged"
- `code` (text, caption "A real window boundary from this run"): two consecutive chunk excerpts from the artifact cache where a numbered step is split (selected by a pure detector: chunk ends inside a line matching `^\d+[.)]` / `^[a-z][.)]`), ≤ 12 lines.
- Scene: as step 1. `parser.status` warning, badge `{facts:…pages_low_text} pages < 200 chars` (warning). `chunker.status` warning, badge `headers in {facts:…header_chunk_share}` (warning). `qrels` badge `indexed {text_layer_fixed.gold_pages_indexed}` (warning). Query flow uses a real query whose relevant page is low-text: `vector→retriever` response then `retriever→qrels` kind `error`, label "relevant page has no text".
- Hypothesis: gold pages indexed 0.90–0.95; header share 0.6–0.9 of chunks.

## Step 3 — `ocr-fallback` · `technique` · measurement `ocr_fallback_fixed`

- `short`: "OCR fallback" · `title`: "OCR only the pages that need it"
- `body`:
  1. "Decide per page: if the text layer has fewer than 200 characters, render the page and run OCR (Docling with RapidOCR, on CPU). {facts:ocr_fallback_fixed.pages_ocr} pages take that path; the rest keep their exact born-digital text."
  2. "Relevant pages indexed rise from {text_layer_fixed.gold_pages_indexed} to **{ocr_fallback_fixed.gold_pages_indexed}**, and recall@5 moves from {text_layer_fixed.recall_at_5} to {ocr_fallback_fixed.recall_at_5}. Ingestion slows from {text_layer_fixed.ingest_ms_per_page} to {ocr_fallback_fixed.ingest_ms_per_page} per page, averaged over all pages."
- `callout` (tip): "Route by evidence, not by file type: characters in the text layer, image coverage, or a failed language check. Most \"scanned\" PDFs only need OCR on a handful of pages."
- `changes`: add "OCR on pages under 200 characters" · update "Relevant pages indexed {a} to {b}"
- `code` (python, caption "Per-page OCR fallback"):
  ```python
  OCR_MIN_CHARS = 200

  async def extract(pdf: Path, converter: DocumentConverter) -> list[PageText]:
      pages = []
      for ref, text in pdf_text_layer(pdf):
          if len(normalise(text)) < OCR_MIN_CHARS:
              text = await converter.ocr_page(pdf, ref.page, preset="rapidocr")
          pages.append(PageText(ref=ref, text=text))
      return pages
  ```
- `in_production`:
  - "In document-processing pipelines built on layout and OCR services, the first big win was routing: keep the native text where it exists, OCR only pages without a usable text layer. Running OCR on everything cost more, took longer, and replaced perfect text with slightly wrong text."
  - "Page-level routing also made failures debuggable. Every chunk carried the extraction path that produced it, so a bad answer could be traced to an OCR page in minutes."
- Scene: `ocr` enters active, badge `{facts:…pages_ocr} pages` (info); link `parser-ocr` dashed; flows add `parser→ocr` (request, label "low-text page") and `ocr→parser` (response, payload real OCR excerpt) between `pdfs→parser` and `parser→chunker`. `qrels` badge `indexed {ocr_fallback_fixed.gold_pages_indexed}` (good).
- Hypothesis: gold pages indexed +4–7 pp; recall@5 +0–3 pp; ingest/page ×10–40.

## Step 4 — `ocr-everything` · `tradeoff` · measurement `ocr_all_fixed`

- `short`: "OCR everything" · `title`: "Why not OCR every page?"
- `body`:
  1. "Treat the archive as if it were scanned: ignore the text layer and OCR all {facts.pages_total} pages. Ingestion time goes from {ocr_fallback_fixed.ingest_ms_per_page} to **{ocr_all_fixed.ingest_ms_per_page}** per page."
  2. "On pages that did have a text layer, OCR output differs from it by a character error rate of {facts:ocr_all_fixed.cer_ocr_vs_text_layer}: part numbers, table cells and small print come out slightly wrong. Recall@5 is {ocr_all_fixed.recall_at_5}, against {ocr_fallback_fixed.recall_at_5} with the fallback."
- `callout` (warning): "OCR is the slowest stage of ingestion and the only one that can corrupt correct text. Run it where it changes the outcome."
- `changes`: update "OCR on every page, text layer ignored" · update "Ingest/page {a} to {b}"
- `code`: null
- `in_production`: []
- Scene: `parser.status` muted, sublabel "text layer ignored"; `ocr.status` warning, badge `{ocr_all_fixed.ingest_ms_per_page}/page` (warning); flow `pdfs→parser` then `parser→ocr` label "all pages" with `duration_ms` = measured mean per-page OCR time; `ocr→parser` response.
- Hypothesis: ingest/page ≥ 3× fallback; CER 2–8%; recall within ±3 pp of fallback.

## Step 5 — `recursive` · `technique` · measurement `recursive_overlap`

- `short`: "Recursive split" · `title`: "Split on structure first, with overlap"
- `body`:
  1. "Back to the fallback text. Instead of cutting every 400 tokens, split on the strongest boundary available (blank lines, then line breaks, then sentences) and let consecutive chunks share 60 tokens."
  2. "Recall@5 moves from {ocr_fallback_fixed.recall_at_5} to **{recursive_overlap.recall_at_5}**, MRR from {ocr_fallback_fixed.mrr} to {recursive_overlap.mrr}. Overlap costs index size: {facts:recursive_overlap.chunks} chunks instead of {facts:ocr_fallback_fixed.chunks}."
- `callout` (tip): "Overlap is a patch for bad boundaries. When structure is available, a better boundary beats a bigger overlap."
- `changes`: update "Recursive splitter: paragraph, line, sentence" · add "60-token overlap"
- `code` (python, caption "Recursive split keeps paragraphs and steps together"): ≤ 20-line `recursive_split` with the separator list.
- Scene: `ocr` idle (still in pipeline), `chunker.sublabel` "recursive 400 / 60 overlap", badge `recall@5 {recursive_overlap.recall_at_5}`.
- Hypothesis: recall@5 +0–5 pp vs fixed; chunks +15–20%.

## Step 6 — `layout-aware` · `technique` · measurement `layout_sections`

- `short`: "Layout-aware" · `title`: "Chunk by section with a layout model"
- `body`:
  1. "A layout model (Docling) labels every region of every page: section headers, paragraphs, list items, tables, page headers and footers. That turns a flat text stream into a document tree. Chunks now start at section headings, tables stay whole, running headers are dropped, and every chunk is prefixed with its heading path, e.g. *{example.heading_path}*."
  2. "Recall@5 reaches **{layout_sections.recall_at_5}** (fixed windows on the same pages: {ocr_fallback_fixed.recall_at_5}) and MRR {layout_sections.mrr}. The price moves to ingestion: layout analysis takes {layout_sections.ingest_ms_per_page} per page on CPU."
- `callout` (insight): "Heading paths are retrieval features. *Fuel servicing > Emergency procedures > Shutdown* inside the chunk matches the way people ask, even when the paragraph itself never repeats those words."
- `changes`: update "Docling layout analysis replaces pypdf" · add "Section chunks with heading path prefix" · remove "Running page headers and footers"
- `code` (python, caption "Section chunking over layout items"):
  ```python
  def section_chunks(items: list[LayoutItem], max_tokens: int, count: Counter) -> list[Chunk]:
      chunks, path, buf = [], [], []
      def flush():
          if buf:
              chunks.append(Chunk.join(" > ".join(path), buf))
              buf.clear()
      for item in items:
          if item.label == "section_header":
              flush()
              path[item.level - 1:] = [item.text]
          elif item.label == "table":
              flush()
              chunks.extend(table_chunks(" > ".join(path), item, count))
          else:
              if buf and count(buf, item) > max_tokens:
                  flush()
              buf.append(item)
      flush()
      return chunks
  ```
- `in_production`:
  - "Layout services that return section headings, tables and reading order changed retrieval more than any embedding model swap we tried. Prefixing chunks with their heading path and keeping tables intact fixed most 'the answer is in the manual but search cannot find it' reports."
- Scene: `parser.sublabel` "Docling layout model", badge `headers removed` (good) only if `facts:layout_sections.header_chunk_share == 0` (measured); `ocr.sublabel` "bitmap regions only"; `chunker.sublabel` "sections + heading path"; `retriever` badge `recall@5 {layout_sections.recall_at_5}` (good). Flow payload: top chunk excerpt starting with its heading path.
- Hypothesis: recall@5 +5–15 pp vs fixed; ingest/page 0.5–2 s.

## Step 7 — `chunk-size` · `tradeoff` · measurement `layout_large`

- `short`: "Chunk size" · `title`: "Bigger sections: more recall, more context to pay for"
- `body`:
  1. "Allow sections up to 1,200 tokens instead of 400. Each retrieved chunk now covers more pages, so recall@5 moves from {layout_sections.recall_at_5} to {layout_large.recall_at_5}."
  2. "Every query now carries **{layout_large.context_tokens}** tokens of context instead of {layout_sections.context_tokens}. Whatever generates the answer pays for those tokens on every request, and long chunks dilute the passage that matters."
- `callout` (warning): "Recall@k across different chunk sizes is not a fair fight: larger chunks see more pages per slot. Always report context tokens next to recall."
- `changes`: update "Section cap 400 to 1,200 tokens" · update "Context tokens {a} to {b}"
- Scene: as step 6; `chunker.sublabel` "sections ≤ 1,200 tokens"; `vector` sublabel `{facts:layout_large.chunks} chunks`; `retriever.status` warning, badge `{layout_large.context_tokens} tokens` (warning).
- Hypothesis: recall@5 +3–10 pp; context tokens ×2–3.

## Step 8 — `recap` · `recap` · measurement `layout_sections`

- `short`: "Recap" · `title`: "Recap: fix ingestion before tuning retrieval"
- `body`:
  1. "Per-page **OCR fallback** indexed {ocr_fallback_fixed.gold_pages_indexed} of relevant pages instead of {text_layer_fixed.gold_pages_indexed}, without paying OCR on every page. **Layout-aware section chunks** raised recall@5 from {text_layer_fixed.recall_at_5} to {layout_sections.recall_at_5} with the same embedding model and the same search."
  2. "Ingestion got slower ({text_layer_fixed.ingest_ms_per_page} to {layout_sections.ingest_ms_per_page} per page), but it runs once per document while retrieval runs on every query. Chunk size is a separate decision, measured in context tokens as well as recall."
- `callout` (insight): "Version your ingestion like code. Every chunk should record the extractor, OCR path and chunker that produced it, so you can re-ingest and compare."
- Scene: final state of step 6, no warnings.

---

## Narrative ↔ claims map

| Sentence | Claim |
|---|---|
| Steps 1–2 "Only … of the relevant pages contribute any text" | C1 |
| Step 3 "Relevant pages indexed rise"; "Ingestion slows" | C2, C3 |
| Step 4 "Ingestion time goes from … to" (several-fold) | C4 |
| Step 6 "Recall@5 reaches … (fixed windows …)" | C5 |
| Step 7 "Every query now carries … instead of" | C6 |

Recall changes in steps 3, 4, 5 and 7 are stated as "moves from X to Y" without a direction claim.
