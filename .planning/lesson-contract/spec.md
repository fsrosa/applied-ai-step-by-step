---
state: confirmed
complexity: complex
ticket: N/A
branch: main
---

# Specification: Lesson Contract

## 1. Summary & Goals

The lesson contract is the **only** boundary between `lab/` (Python; measures real runs and exports `lessons/<id>.json`) and `site/` (Astro + React islands; replays JSON, never calls an LLM). It defines:

1. The **lesson document**: metadata, metric definitions, steps, a scene snapshot per step, per-step measured metric values, and provenance.
2. The **catalog document** (`lessons/catalog.json`): tracks and lesson entries with `ready | coming_soon` status for the sidebar.
3. **Validation rules** beyond the shape (cross-references, chapter order, metric completeness), implemented as pure derivers.
4. **Generated artifacts**: JSON Schema and TypeScript types, plus a CI-able `check` that fails on stale generated files or any invalid file in `lessons/`.
5. **Replay semantics**: how the site must interpret a step transition, so lab and site agree without sharing code.

Goals:
- Lab and site can be built in parallel against this spec and `example-lesson.json` (shipped later as `contract/fixtures/structured-outputs-tool-calling.example.json`).
- Expressive enough for all 9 v1 lessons (see §8) while staying hand-authorable.
- Every displayed number is auditable back to a model, dataset, run date and lab commit.

Non-goals: rendering, icons, colours, animation timing (site concerns); how the lab measures (lab concern); i18n.

Reference findings that shaped this design: `.planning/lesson-contract/research.md`.

---

## 2. Data Model (source of truth: Pydantic v2 in `contract/`)

Conventions for every model:
- `ConfigDict(extra="forbid", frozen=True, json_schema_serialization_defaults_required=True)`. Unknown keys fail.
- JSON keys are `snake_case` (same in Python and TS; no aliasing).
- Optional blocks are `X | None` (serialized as `null`, never omitted). Optional lists default to `[]`. Exported files therefore always contain every key, and the generated TS types have no `?:` fields; the site never handles `undefined`.
- Ids (lesson, step, metric, entity, link, flow, group, track) match `^[a-z0-9]+(?:[-_][a-z0-9]+)*$`, max 64 chars.
- Text fields: `body`, `callout.text`, `in_production`, `goals[].text` accept **restricted inline Markdown**: `` `code` ``, `**bold**`, `*em*`, `[text](https://…)`, with the exact grammar in §2.7. Raw HTML is rejected (rule L14). All other strings are plain text.

### 2.1 Lesson (`lessons/<id>.json`)

| Field | Type | Notes |
|---|---|---|
| `schema_version` | `Literal[1]` | Integer major version. Bumped only on a breaking change; additive changes keep it. |
| `id` | id | Must equal the file name stem (rule X3). |
| `title` | str, 3..80 | |
| `summary` | str, 10..240 | One sentence; also used as meta description. |
| `level` | `beginner \| intermediate \| advanced` | |
| `minutes` | int, 1..60 | Reading time. |
| `layout` | `Layout` | Grid size shared by all steps. |
| `metrics` | `list[MetricDef]`, 1..8 | Declared order = chip order. |
| `goals` | `list[Goal]`, 1..6 | "What you will see" list, each linked to a step. |
| `steps` | `list[Step]`, 3..12 | Reading order. |
| `provenance` | `Provenance` | Auditability of all numbers. |

`Layout`: `{ cols: int 1..12, rows: int 1..8 }`. Entities occupy one cell; `(col, row)` is zero-based with `(0, 0)` top-left. The site scales the grid to its viewport; no auto-layout.

`Goal`: `{ text: str, step: step_id }`.

### 2.2 Metrics

`MetricDef`:

| Field | Type | Notes |
|---|---|---|
| `id` | id | e.g. `latency_p50_ms`. |
| `label` | str, ≤ 24 | Chip label, e.g. `Latency p50`. |
| `description` | str | Tooltip: what is measured and how (aggregation, sample). |
| `format` | `integer \| decimal \| percent \| duration_ms \| usd` | Drives display. |
| `precision` | int, 0..6 | Decimal places for display. |
| `unit` | str \| null | Suffix for `integer`/`decimal` (`tokens`, `calls`). Must be `null` for `percent`, `duration_ms`, `usd` (rule L17). |
| `better` | `up \| down` | Direction of improvement; drives delta colouring. |

Value conventions (rule L17): all values ≥ 0; `percent` stored as a **fraction 0..1** (display ×100); `duration_ms` in milliseconds; `usd` in dollars. Recommended canonical metrics for the lab: `tokens_per_request`, `ttft_ms`, `latency_p50_ms`, `latency_p95_ms`, `cost_per_1k_usd` (cost per 1,000 requests; per-request costs are too small to read), `recall_at_k`, `mrr`, `faithfulness`, `parse_failure_rate`, `llm_calls_per_request`, `tool_calls_per_task`, `success_rate`. The ids are a recommendation, not an enum: each lesson declares its own.

Per-step values: `Step.metrics: dict[metric_id, float | None]`. **Exactly** the declared metric ids, no more, no fewer (rule L4). `null` means "not measured at this step" (e.g. a problem step before the pipeline exists) and renders as `—`.

### 2.3 Step

| Field | Type | Notes |
|---|---|---|
| `id` | id | Stable anchor (deep links, goals). Unique in lesson. |
| `short` | str, ≤ 20 | Stepper label. |
| `chapter` | `problem \| technique \| tradeoff \| recap` | Ordering rule L5. |
| `title` | str, ≤ 80 | |
| `body` | `list[str]`, 1..4 | Paragraphs, inline Markdown. |
| `callout` | `Callout \| None` | `{ kind: insight \| tip \| warning, text }`. |
| `changes` | `list[Change]`, 0..6 | `{ op: add \| remove \| update, text ≤ 80 }`. Authored "what changed vs previous step"; not derived. |
| `code` | `CodeSnippet \| None` | `{ language: python \| typescript \| json \| yaml \| bash \| sql \| text, source, caption: str \| None }`. `source` ≤ 40 lines (rule L21). |
| `in_production` | `list[str]` | Paragraphs of generic real-world experience; `[]` = none. At least one step per lesson must have it (rule L15). |
| `metrics` | `dict[str, float \| None]` | See §2.2. |
| `measurement` | `Measurement \| None` | `{ variant: id, sample_size: int ≥ 1 }`: which lab variant produced this step's numbers, over how many samples. Required when any metric value in the step is non-null (rule L22). |
| `trace_url` | `str \| None` | Optional Langfuse trace for this step's variant. Must start with `https://` (rule L20). Site hides the link when `null`. |
| `scene` | `Scene` | Full snapshot (not a diff). |

### 2.4 Scene

`Scene`: `{ entities: list[Entity], links: list[Link], flows: list[Flow], groups: list[Group] }`.

**Entity** (persists by `id` across steps; the site animates enter/move/update/exit by diffing ids, see §5):

| Field | Type | Notes |
|---|---|---|
| `id` | id | Unique in scene. Same id across steps must keep the same `kind` (rule L16). |
| `kind` | `EntityKind` | Semantic type; site maps to an icon. |
| `label` | str, ≤ 24 | |
| `sublabel` | str \| None, ≤ 32 | e.g. `via LiteLLM`, `top-6 by embedding`. |
| `col`, `row` | int ≥ 0 | Within `layout` (rule L10). One entity per cell per step. |
| `status` | `idle \| active \| warning \| error \| muted` | Default `idle`. `active` = on the hot path now; `muted` = present but not in use. |
| `badges` | `list[Badge]`, 0..3 | `{ text ≤ 24, tone: neutral \| info \| good \| warning \| bad }`. |

`EntityKind` enum (26): `client, human, service, llm, agent, tool, mcp_server, gateway, cache, guardrail, validator, retriever, search_index, vector_db, database, embedder, reranker, processor, ocr, document, dataset, evaluator, observability, checkpointer, queue, generic`.

"New" and "removed" are **not** statuses: they are derived by the site from the diff (an entity absent from the next snapshot cannot carry a state).

**Link** (persists by `id`, undirected identity, directed drawing):

| Field | Type | Notes |
|---|---|---|
| `id` | id | Unique in scene. |
| `source`, `target` | entity id | Must exist in the same scene (rule L7). No self-loops. At most one link per unordered entity pair (rule L8). |
| `label` | str \| None, ≤ 32 | |
| `style` | `solid \| dashed \| muted \| broken` | `dashed` = conditional/optional edge (e.g. LangGraph conditional edge, async telemetry); `muted` = exists but unused this step; `broken` = failed dependency (e.g. primary model down). |
| `arrow` | `end \| both \| none` | Drawing hint, `end` points at `target`. |

(`source`/`target` instead of `from`/`to`: `from` is a Python keyword and would need aliasing in every model.)

**Flow** (an animated token along a path of entities):

| Field | Type | Notes |
|---|---|---|
| `id` | id | Unique in scene. |
| `path` | `list[entity id]`, ≥ 2 | Each consecutive pair must be connected by a link in this scene, in either direction (rule L9). |
| `kind` | `request \| response \| error \| event` | `error` = the token fails at the last entity; `event` = fire-and-forget (traces, queue messages). |
| `label` | str \| None, ≤ 32 | Short caption, e.g. `retry + validation error`. |
| `payload` | str \| None, ≤ 120 | Truncated preview of what travels, e.g. `{"origin": "LIS", …}`. |
| `order` | int ≥ 0 | Sequencing: groups with equal `order` play concurrently; groups play in ascending order. Gaps allowed. |
| `duration_ms` | float \| None | Optional measured duration of this hop group; site may scale animation speed (clamped) so slow hops look slow. |

**Group** (visual boundary, e.g. "Hybrid retrieval", "LangGraph graph", "Worker: researcher"): `{ id, label ≤ 32, members: list[entity id] (≥ 1) }`. Members must exist; an entity belongs to at most one group (rule L11). The site draws a box around the members' bounding cells.

### 2.5 Provenance

| Field | Type | Notes |
|---|---|---|
| `placeholder` | bool | `true` = numbers are illustrative, not measured. Site shows a banner. Ready lessons must be `false` (rule C2). |
| `run_date` | date (`YYYY-MM-DD`) | Date of the lab run. Not in the future (rule L19). |
| `lab_commit` | str, `^[0-9a-f]{7,40}$` | Git commit of `lab/` that produced the run. |
| `models` | `list[ModelRef]`, ≥ 1 | `{ role: str (e.g. generator, judge, embedder, reranker), name: str }`. `name` is the **upstream model id** resolved by the LiteLLM gateway (e.g. `gpt-6-luna`), **not** the gateway alias (e.g. `chat-small`): aliases are infra-internal and can be remapped. `role` carries what the alias was for. Never hard-coded in lesson logic. |
| `datasets` | `list[DatasetRef]`, ≥ 1 | `{ name, url (https), license, subset: str \| None, sample_size: int \| None, revision: str \| None }`. `revision` pins the exact dataset version used (e.g. Hugging Face commit sha); `null` when the source has no revisions. Public datasets only. |
| `notes` | str \| None | e.g. pricing table used for cost. |

### 2.6 Catalog (`lessons/catalog.json`)

```text
Catalog      { schema_version: Literal[1], tracks: list[Track] (≥ 1) }
Track        { id, title ≤ 40, summary: str | None, lessons: list[CatalogEntry] (≥ 1) }
CatalogEntry { id (lesson id), title, summary: str | None (≤ 240), status: ready | coming_soon }
```
`summary` is one plain sentence for catalog cards (not Markdown), so `coming_soon` entries without a file read well. It is independent of the lesson's own `summary`: no cross-file rule compares them.

### 2.7 Inline Markdown grammar

Reference tokenizer: `lesson_contract.markdown.parse_inline(text) -> list[Token]`; the site implements the TypeScript twin. Both test against `contract/fixtures/markdown-vectors.json` (`[{case, input, tokens}]`, tokens as `{type, text}` plus `href` for links). Output is a **flat** list of tokens `text | code | strong | em | link`, each with plain `text` (escapes already resolved); adjacent literal text is merged into one `text` token; `""` → `[]`.

Scan left to right; at each position the first matching rule applies:

1. **Escape.** `\` followed by one of `` \ ` * [ ] ( ) `` produces that character as literal text. A `\` before any other character (or at the end) is a literal backslash.
2. **Code span.** `` ` `` followed by at least one character and the next `` ` `` → `code` with the content verbatim (no escapes, no markers, no trimming). No closing backtick, or `` `` `` (empty) → the backtick is literal. Code spans cannot contain a backtick.
3. **Strong.** `**` opens only if the next character exists and is not whitespace. It closes at the first unescaped `**` that is preceded by a non-whitespace character and comes after at least one content character. Content is plain text (escapes resolved; `*`, `` ` ``, `[` are literal inside). No valid closer → both `*` are literal and scanning continues after them.
4. **Em.** A single `*` (not followed by `*`) opens only if the next character exists and is not whitespace; it closes at the first unescaped `*` preceded by a non-whitespace character. Content is plain text as for strong. No valid closer → the `*` is literal. Emphasis may be intraword (`snake*case*name`).
5. **Link.** `[text](href)`: `text` runs to the first unescaped `]` (escapes resolved; an unescaped `[` inside makes the outer `[` literal; must be non-empty), then `(` must follow immediately, and `href` runs to the first `)`. Valid only if `href` starts with `https://`, has something after the scheme and contains no whitespace; otherwise the `[` is literal. Link text is plain (no formatting inside).
6. Anything else is literal text, including `<`, `>`, `_` and `#`.

Whitespace means space, tab, LF, CR. There is **no nesting**: markers inside strong, em and link text are literal, so `**a *b* c**` is one strong token `a *b* c`, and `**bold *em***` is strong `bold *em` followed by text `*`. Authors who need a literal marker escape it (`\*`).
Array order is display order; prev/next navigation flattens tracks in order. `title` is duplicated so `coming_soon` entries need no file; rule C3 keeps it consistent when a file exists. Proposed v1 catalog: `.planning/lesson-contract/example-catalog.json`.

---

## 3. Validation Rules (Layer 1 derivers)

Shape, types, enums, lengths and ranges are enforced by Pydantic field constraints. Everything below is a **pure deriver** in `contract/src/lesson_contract/rules.py` returning `list[Issue]` where `Issue = { code, path, message, file, severity }` (`path` like `steps[3].scene.flows[1].path[2]`; `file` is `""` for single-document rules and set by cross-file rules and `check`; `severity` is `error | warning`, default `error`). Derivers never raise and never do I/O.

`Lesson` has a `model_validator(mode="after")` that calls `lesson_issues(lesson, today)` and raises `ContractViolation` (a `ValueError` carrying `.issues`) listing all **errors**, so the lab **cannot construct** an invalid lesson. Warnings never block construction; `check` reports them. `today` comes from the validation context (`Lesson.model_validate(data, context={"today": date})`), defaulting to `date.today()`. `Catalog` does the same with `catalog_issues`.

Issues raised while turning a file into a model (not rules, but reported by `check`/`fmt` with the same output format): `invalid_json` (malformed JSON), `invalid_shape` (a Pydantic field constraint, path from the error location), `catalog_missing` (`lessons/catalog.json` absent).

**Lesson rules** (`lesson_issues(lesson) -> list[Issue]`):

| Code | Rule |
|---|---|
| L1 `duplicate_step_id` | Step ids unique. |
| L2 `duplicate_metric_id` | Metric ids unique. |
| L3 `goal_unknown_step` | `goals[].step` references an existing step id. |
| L4 `metric_values_mismatch` | Each step's `metrics` keys equal the declared metric ids exactly (missing or extra both fail). |
| L5 `chapter_order` | First step is `problem`; last step is `recap`; all `recap` steps are contiguous at the end; at least one `technique`. |
| L6 `duplicate_scene_id` | Within a scene: entity ids, link ids, flow ids, group ids each unique. |
| L7 `link_unknown_entity` / `link_self_loop` | Link endpoints exist in the scene and differ. |
| L8 `duplicate_link_pair` | At most one link per unordered entity pair. |
| L9 `flow_unknown_entity` / `flow_no_link` | Every path entity exists; each consecutive pair is linked (either direction). |
| L10 `entity_out_of_bounds` / `entity_cell_collision` | `0 ≤ col < cols`, `0 ≤ row < rows`; no two entities in the same cell in a step. |
| L11 `group_unknown_member` / `group_overlap` | Members exist; an entity is in at most one group. |
| L14 `raw_html` | No `<tag` / `</tag` / `<!` patterns (`<[A-Za-z/!]`) in the non-code tokens of Markdown fields (tokenized per §2.7). `<` followed by space or digit (e.g. `p95 < 2 s`) is allowed, and anything inside a code span is code (`` `List<int>` `` is fine). |
| L15 `missing_in_production` | At least one step has non-empty `in_production`. |
| L16 `entity_kind_changed` | An entity id reused across steps keeps the same `kind`. |
| L17 `metric_value_invalid` / `metric_unit_invalid` | Values ≥ 0; `percent` values ≤ 1; `unit` is `null` for `percent`, `duration_ms`, `usd`. |
| L19 `run_date_in_future` | `provenance.run_date ≤ today` (today injected as a parameter to keep the deriver pure). |
| L20 `trace_url_scheme` | `trace_url` and dataset `url` start with `https://`. |
| L21 `code_too_long` | `code.source` ≤ 40 lines. |
| L22 `measurement_missing` | A step with any non-null metric value has `measurement`. |

(L12, L13, L18 were folded into Pydantic field constraints: badge count, id uniqueness lists, step count.)

**Layout lint** (also returned by `lesson_issues`, `severity: warning`; printed by `check`, which still exits 0 when there are only warnings):

| Code | Rule |
|---|---|
| W1 `link_crosses_entity` | A link, drawn as the straight segment between the centres of its endpoint cells (`(col + ½, row + ½)`), enters the interior of a third entity's cell in the same scene. Exact arithmetic; a segment that only touches a cell's corner does not count. Path `steps[i].scene.links[j]`. Fix by moving entities or accept the warning. |

**Cross-file rules** (`repository_issues(catalog, lessons_by_file, lesson_errors_by_file, files) -> list[Issue]`, pure; inputs pre-loaded by the orchestrator and keyed by file name, e.g. `rag-hybrid-rerank.json`, so X3 can compare the stem with `lesson.id`):

| Code | Rule |
|---|---|
| C1 `duplicate_catalog_id` | Track ids unique; lesson ids unique across the whole catalog. |
| C2 `ready_lesson_invalid` | `status: ready` requires `lessons/<id>.json` to exist, validate, and have `provenance.placeholder == false`. |
| C3 `catalog_title_mismatch` | If the file exists, catalog `title` equals lesson `title`. |
| C4 `orphan_lesson_file` | Every `lessons/*.json` except `catalog.json` is listed in the catalog. A `coming_soon` entry may have a file (preview), which must still validate. |
| X3 `lesson_id_filename_mismatch` | File stem equals `lesson.id`. |
| X4 `not_canonical` | File bytes equal the canonical serialization (`model_dump_json(indent=2)` + `\n`). Fix with `lesson-contract fmt`. Guarantees every key is present and diffs stay reviewable. `Lesson` normalizes each step's `metrics` keys to the declared metric order on validation (a dict would otherwise keep whatever order the author used, and `fmt` could not restore it). |

**Generated-artifact rules** (in `check`):

| Code | Rule |
|---|---|
| G1 `schema_stale` | `contract/schema/*.schema.json` equal what the current models generate. |
| G2 `ts_stale` | `contract/ts/*.ts` equal what `json2ts` generates from the committed schemas (checked via regenerate + `git diff --exit-code`). |

---

## 4. Generation & Check Commands

Tooling: Python ≥ 3.12, `uv`, Pydantic 2.x in `contract/`; Node 22 + `json-schema-to-typescript` (pinned exact version) as a dev dependency in `contract/package.json` so the contract has no dependency on `site/`.

```bash
# Generate JSON Schema (Python is the source of truth)
uv run --project contract lesson-contract schema --out contract/schema
#   writes contract/schema/lesson.schema.json and contract/schema/catalog.schema.json

# Generate TypeScript types from the committed schemas
npm --prefix contract ci
npm --prefix contract run gen:ts
#   "gen:ts": "json2ts --ignoreMinAndMaxItems -i schema/lesson.schema.json -o ts/lesson.ts --bannerComment \"<banner>\"
#             && json2ts --ignoreMinAndMaxItems -i schema/catalog.schema.json -o ts/catalog.ts --bannerComment \"<banner>\""
#   --ignoreMinAndMaxItems: without it json2ts turns minItems/maxItems into tuple unions
#   (steps: [Step, Step, Step] | [Step, Step, Step, Step] | ...), unusable for the site.
npm --prefix contract run typecheck   # tsc --noEmit --strict on the generated types (typescript pinned)

# Validate everything (lessons, catalog, cross-file rules, canonical form, schema freshness)
uv run --project contract lesson-contract check --lessons lessons --schema contract/schema

# Rewrite lesson/catalog files into canonical form
uv run --project contract lesson-contract fmt lessons
```

Root `Makefile` wrappers (single entry points for humans and CI):

```make
contract/node_modules: contract/package.json contract/package-lock.json
	npm --prefix contract ci

contract-gen: contract/node_modules  ## regenerate schema + TS
	uv run --project contract lesson-contract schema --out contract/schema
	npm --prefix contract run gen:ts

contract-lint: ## ruff + mypy --strict on contract/
	cd contract && uv run ruff check . && uv run ruff format --check . && uv run mypy

contract-check: contract/node_modules ## CI gate; fails on stale generated files or invalid lessons
	uv run --project contract pytest -q contract/tests
	$(MAKE) contract-lint
	uv run --project contract lesson-contract check --lessons lessons --schema contract/schema
	$(MAKE) contract-gen
	npm --prefix contract run typecheck
	git diff --exit-code -- contract/schema contract/ts
```

(`pytest` gets an explicit `contract/tests` path: run from the repo root without one it would also collect other packages' tests, e.g. `lab/`.)

CI: `.github/workflows/contract.yml` runs `make contract-check` on every push and PR touching `contract/**`, `lessons/**`, `Makefile`, or the workflow file. Exit code non-zero on any error (warnings alone exit 0); output is one line per issue on stderr: `<file>: <code> at <path>: <message>`, or `<file>: warning: <code> at <path>: <message>` for warnings.

Schema generation details:
- `Lesson.model_json_schema(mode="serialization")` with a custom `GenerateJsonSchema` subclass that drops per-property `title` keys (otherwise `json2ts` emits a named alias per property, e.g. `export type Label = string`). Model-level titles stay, so TS gets `Lesson`, `Step`, `Entity`, …
- The same subclass drops `default` keys: in the serialization schema every key is required anyway, and `json2ts` inlines a `$ref` that has a sibling `default` instead of using the named type.
- Enums are PEP 695 `type` aliases over `Literal[...]` (`type EntityKind = Literal[...]`), so the schema has named `$defs` and TS gets named unions (`EntityKind`, `Chapter`, `FlowKind`, `Id`, …) while the lab can pass plain strings that mypy still checks.
- Output is `json.dumps(schema, indent=2, sort_keys=True) + "\n"` for byte-stable diffs. Each schema gets `$id` (`https://github.com/fsrosa/applied-ai-step-by-step/contract/schema/lesson.schema.json`) and `$schema` (draft 2020-12).

Site consumption (site-side, documented here for alignment): `import type { Lesson } from "@contract/lesson"` via a tsconfig path alias to `../contract/ts/*` (or a relative import of `contract/ts/lesson.ts` / `contract/ts/catalog.ts`; no build step); lesson JSON is read at build time from `../lessons/`. The site trusts `check`; it does not re-validate at runtime.

---

## 5. Replay Semantics (normative for `site/`)

1. **Snapshot diff.** On moving from step A to step B, compare scene entities by id: in A only → *exit*; in both with any changed field → *update* (position change → *move*); in B only → *enter*. Links diff the same way by id. Phases run in order: exits → updates/moves → enters → link changes → flows start. A link whose source or target entity exits disappears **in the exit phase**, together with that entity (it is never drawn dangling); the link-changes phase only handles the remaining link exits, updates and enters. This animated diff applies only to **adjacent** navigation (A and B consecutive in reading order, either direction). A **jump** is any non-adjacent navigation (deep link, chapter or step picker, skipping ahead or back): it renders the target step's snapshot directly, with no intermediate steps and no enter/exit animation.
2. **Flows.** Group flows by `order`, ascending. Flows in a group start together; the next group starts when the slowest flow of the current group finishes. After the last group, pause briefly and loop the whole sequence while the step is visible. `request`/`response`/`event` tokens end with a success marker; `error` tokens end with a failure marker on the last path entity. Speed is a site constant unless `duration_ms` is present.
3. **Metrics.** One chip per declared metric, in declared order. Values tween from the **currently displayed** value to B's value (on adjacent navigation that is the previous step's value; on a jump it is whatever the chip showed, and with nothing displayed or a `null` on either side the value is shown without a tween). `delta = value(B) − value(A)` where A is the step immediately before B in reading order, **always**, whatever step the reader came from (jumps and deep links included). No delta if either value is `null` or B is the first step. Classification: `improved` if (`better=up` and delta > 0) or (`better=down` and delta < 0); `regressed` if the opposite; `unchanged` if delta == 0. Colour comes only from this classification (no absolute thresholds in v1).
4. **Formatting.** `percent`: `value × 100` with `precision` and `%`. `duration_ms`: `< 1000` → `N ms`, else seconds with one decimal. `usd`: `$` + `precision` decimals. `integer`/`decimal`: thousands separators + optional `unit`. `null`: `—`.
   Precise rules (shared by `lesson_contract.format_value` and the site; golden set in `contract/fixtures/format-vectors.json`, which both sides test against):
   - **Rounding (decimal representation, half-up):** numbers are rounded as the reader sees them printed, never as binary floats. Algorithm:
     1. Take the **shortest round-trip decimal string** of the float64 value: Python `repr(float(v))`, JavaScript `String(v)` (`Number#toString`). Both produce the same digits; only the notation differs (`1e-07` vs `1e-7`, `1e+16` vs `10000000000000000`), so parse it as `[-]digits[.digits][e±exp]` into an exact decimal (digits × 10^exp).
     2. Scale by a **decimal point shift**, never a float multiply/divide: percent shifts +2 (×100), seconds shift −3 (÷1000).
     3. Round to the target number of decimals **half-up on the magnitude** (ties away from zero) by looking at the first dropped digit (`≥ 5` → increment the kept digits). Python: `Decimal(repr(v)).scaleb(k).quantize(Decimal(1).scaleb(-p), ROUND_HALF_UP)`. TypeScript: a digit-string routine (BigInt or string arithmetic). **Not** `toFixed`, `Intl.NumberFormat`, `Math.round` or Python `round`/`format`, which all work on the binary value or round ties to even.
     Consequences: `1150 ms` → `1.2 s`, `2650 ms` → `2.7 s`, `1.005` usd → `$1.01`, `2.5` at precision 0 → `3`, `0.145` percent at precision 0 → `15%`. Reference JS implementation: `contract/scripts/format-reference.mjs` (checked against the vectors by the contract tests).
   - **Grouping:** every number gets `,` thousands separators on its integer part (all formats, e.g. `1,234.6 s`, `$1,234.50`); `.` is the decimal point; decimals are padded to the requested count.
   - `percent`: `<n>%`, `precision` decimals, no space. `usd`: `$<n>`, `precision` decimals.
   - `duration_ms`: round the value in ms to `precision` decimals first; if that **rounded** value is `< 1000` → `<rounded> ms`; otherwise seconds: the original value shifted −3 and rounded once to exactly one decimal (`precision` ignored), `<n> s`. So `999.4` → `999 ms`, `999.6` (precision 0) → `1.0 s`, `999.94` (precision 1) → `999.9 ms`, `1049.6` → `1.0 s` (no double rounding).
   - `integer` / `decimal`: `<n>` with `precision` decimals, then ` <unit>` (one space) when `unit` is non-empty.
   - `null` → `—` (U+2014), no unit.
5. **Optional blocks.** Hide `callout`, `code`, `trace_url`, `measurement`, `in_production` when `null`/empty. Show a visible "illustrative numbers" banner when `provenance.placeholder` is `true`.
6. **Catalog.** `ready` → linked lesson. `coming_soon` → visible, non-navigable "coming soon" entry (preview builds may link to it if a file exists).

---

## 6. Layered Architecture Plan (Inside-Out)

- **Layer 1: Derivers (pure)**
  - `contract/src/lesson_contract/models.py`: Pydantic models and enums (§2). Field constraints only; one `model_validator` on `Lesson` and `Catalog` delegating to derivers.
  - `contract/src/lesson_contract/rules.py`: `lesson_issues(lesson, today) -> list[Issue]`, `catalog_issues(catalog) -> list[Issue]`, `repository_issues(...) -> list[Issue]`, `canonical_json(model) -> str` (any contract model, `Lesson` and `Catalog` included), `is_canonical(text, model) -> bool`.
  - `contract/src/lesson_contract/formatting.py`: `format_value(value: float | None, metric: MetricDef) -> str` (§5.4); re-exported from `lesson_contract.authoring` and `lesson_contract`.
  - `contract/src/lesson_contract/issues.py`: `Issue` dataclass (`severity`, `is_error`), `errors(issues)` / `warnings(issues)` filters and code constants.
  - `contract/src/lesson_contract/markdown.py`: `parse_inline(text) -> list[Token]`, `Token(type, text, href=None)` with `to_json()` (§2.7); used by L14.
  - `contract/src/lesson_contract/schema_gen.py`: `build_schemas() -> dict[str, str]` (filename → serialized schema text). Pure: models in, strings out.
  - `contract/src/lesson_contract/authoring.py`: thin constructors for the lab (`entity`, `badge`, `link`, `flow`, `sequence`, `group`, `scene`, `step`, `added`/`updated`/`removed`, `callout`, `code`, `measured`, `evolve`). Each returns a validated model; no rules or defaults of its own.
- **Layer 2: Orchestration**
  - `contract/src/lesson_contract/parsing.py`: `parse_document(model, text, today) -> (model | None, list[Issue])`; converts Pydantic errors into issues (rule issues unwrapped from `ContractViolation`, others as `invalid_json` / `invalid_shape`).
  - `contract/src/lesson_contract/check.py`: `run_check(lessons_dir, schema_dir: Path | None, today) -> list[Issue]`. Loads files via adapter, parses each (collecting parse errors per file instead of stopping), calls derivers, compares `build_schemas()` to committed files (G1); `schema_dir=None` skips G1. Both return errors and the layout warnings of every lesson that parsed; filter with `Issue.is_error`. `validate_repository(lessons_dir, today=None) -> list[Issue]` is the same without G1 (`today` defaults to `date.today()`), for the lab's export/publish steps, which validate what they write without depending on generated-file state. (G2 is not in-process: it is the `make contract-check` regenerate + `git diff` step.)
  - `contract/src/lesson_contract/fmt.py`: `run_fmt(lessons_dir, today) -> FmtResult(rewritten: list[Path], issues: list[Issue])` rewrites non-canonical valid files and reports the invalid ones it left untouched.
- **Layer 3: Adapters**
  - `contract/src/lesson_contract/fs.py`: read lesson/catalog files, list `lessons/*.json`, write schema files. No rules here.
- **Layer 4: Entrypoints**
  - `contract/src/lesson_contract/cli.py`: `lesson-contract schema | check | fmt` (argparse; `[project.scripts]` entry point). `check` exits 1 on errors and prints warnings without failing.
  - `Makefile` targets `contract-gen`, `contract-check`.
  - `.github/workflows/contract.yml`.
  - `contract/package.json` scripts `gen:ts`.
- **Public Python API for `lab/`:** `from lesson_contract import Lesson, Step, Scene, Entity, Link, Flow, MetricDef, Provenance, Catalog, canonical_json` (plus every other model, `Issue`, `ContractViolation`, the rule derivers, `format_value`, `run_check` and `validate_repository`). The lab builds models with `lesson_contract.authoring`, writes `canonical_json(lesson)` / `canonical_json(catalog)`, and validates with `validate_repository(Path("lessons"))`.

## 7. Files Impacted

- **Files to Modify:**
  - `.gitignore`: add `contract/node_modules/`, `.venv/`, `__pycache__/` if missing (already covered by the generic `node_modules/`, `.venv/`, `__pycache__/` patterns; no change needed).
  - `README.md`: one paragraph on the contract and `make contract-check`.
- **Files to Create:**
  - `contract/pyproject.toml` (package `lesson-contract`, deps `pydantic>=2.9,<3`; dev deps `pytest`, `jsonschema`, `ruff`, `mypy`; script `lesson-contract`), `contract/.python-version` (3.12), `contract/README.md`, `contract/uv.lock`.
  - `contract/src/lesson_contract/{__init__,models,issues,rules,schema_gen,authoring,parsing,check,fmt,fs,cli}.py`.
  - `contract/schema/lesson.schema.json`, `contract/schema/catalog.schema.json` (generated).
  - `contract/package.json` (pinned `json-schema-to-typescript`, `typescript`), `contract/package-lock.json`, `contract/ts/lesson.ts`, `contract/ts/catalog.ts` (generated).
  - `contract/fixtures/structured-outputs-tool-calling.example.json` (from `.planning/lesson-contract/example-lesson.json`, kept valid by tests).
  - `contract/tests/test_lesson_rules.py`, `test_catalog_rules.py`, `test_repository_rules.py`, `test_schema_gen.py`, `test_check.py`, `test_authoring.py`, `conftest.py` (fixture builders).
  - `lessons/catalog.json` (v1 catalog, all `coming_soon` until the lab produces real data).
  - `Makefile`, `.github/workflows/contract.yml`.
  - `docs/architecture/contract/lesson-contract.md` (promoted from `architecture.md` + §5 replay semantics).

## 8. Expressiveness Check (v1 lessons)

| Lesson | Kinds used | Patterns |
|---|---|---|
| 1 Structured outputs & tool calling | client, service, llm, validator, document, tool, retriever | retry loop (error → request), tool loop by `order` |
| 2 RAG naive → hybrid → rerank | client, service, embedder, search_index, vector_db, retriever, reranker, llm | fan-out via equal `order`; group "Hybrid retrieval"; entities enter per step |
| 3 Chunking & OCR ingestion | document, ocr, processor, embedder, vector_db, queue | batch flows (`event`), status `error` on OCR failure |
| 4 Evals | dataset, llm, evaluator, generic (CI) | judge as `evaluator`; regression shown via badges + metric deltas |
| 5 Observability | service, llm, observability, database | `dashed` links + `event` flows for traces |
| 6 LangGraph agent | agent, llm, tool, checkpointer, human | conditional edges `dashed`; loop by repeated orders; human `active` + badge "awaiting approval" |
| 7 Multi-agent + MCP | agent (supervisor + workers), mcp_server, tool | one group per worker; supervisor fan-out |
| 8 Gateway | client, gateway, cache, guardrail, llm ×2 | primary link `broken` + `error` flow, then fallback `request`; cache hit short-circuits |
| 9 Capstone | all of the above | groups for ingestion vs query path |

## 9. Testing & Verification Strategy

- **Unit tests (Layer 1):** one test module per rule family, written in business language (e.g. `test_a_flow_cannot_travel_between_unlinked_components`, `test_a_ready_lesson_cannot_ship_placeholder_numbers`). Each rule: happy path + each failure code + boundary (e.g. `percent` exactly 1.0 valid, 1.0001 invalid; `p95 < 2 s` not flagged as HTML). Builders in `conftest.py` produce a minimal valid lesson to mutate.
- **Schema/TS:** `test_schema_gen.py` asserts determinism (two runs byte-equal), no per-property `title`, and that the example fixture validates against the generated JSON Schema using `jsonschema` (dev dep), proving schema and models agree.
- **Orchestration:** `test_check.py` against a temp `lessons/` tree: valid tree → no issues; orphan file, stale schema, non-canonical file, bad JSON each produce exactly the expected issue code.
- **Realistic seed data:** `contract/fixtures/structured-outputs-tool-calling.example.json` (8 steps, 6 metrics, retry and tool loops) and `lessons/catalog.json` (9 entries, 4 tracks).
- **CI:** `make contract-check` green on the commit that introduces the contract.

## 10. Decisions Taken (revisit candidates)

1. Full scene snapshot per step; site diffs by id (reference model).
2. Arrays with `id` instead of id-keyed dicts (duplicate detection).
3. Grid cells, straight links, no waypoints, one entity per cell.
4. `status` excludes new/removed (derived from diff).
5. `source`/`target` instead of `from`/`to`.
6. `snake_case` JSON keys throughout, no aliasing.
7. Delta-only colouring; no absolute good/bad thresholds in v1.
8. `better: up | down` only; no neutral direction.
9. `percent` stored as fraction; cost recommended per 1,000 requests.
10. `in_production` is per step (list of paragraphs), at least one per lesson.
11. `trace_url` and `measurement` are per step (each step is a lab variant).
12. Restricted inline Markdown instead of HTML.
13. Canonical serialization enforced (`fmt` fixes it).
14. Ready lessons must not be placeholders; the example lives in `contract/fixtures/`, not `lessons/`.
15. `schema_version` is an integer major (`1`).
16. `json-schema-to-typescript` pinned in `contract/package.json` (contract stays independent of `site/`).
17. Formatting rounds the shortest decimal representation half-up (`1150 ms` → `1.2 s`, as a reader would round the printed number; `.planning/decisions.md`) and groups thousands in every format, so Python and TypeScript agree byte for byte.

## 11. Change Log (schema_version 1)

Additive changes keep `schema_version: 1`. A new nullable field defaults to `null`: files written before it still load, and `lesson-contract fmt` adds the key (`not_canonical` until then).

| Change | Kind | Requested by |
|---|---|---|
| `DatasetRef.revision: str \| None` | additive field | lab CR1 (`.planning/lab/spec.md`) |
| `format_value(value, metric)` + `contract/fixtures/format-vectors.json`; §5.4 made precise | additive Python API, clarification | lab CR2 |
| `run_check(..., schema_dir=None)` and `validate_repository(lessons_dir, today=None)` | additive Python API | lab CR3 |
| `canonical_json` documented and tested for `Catalog` | clarification | lab CR4 |
| `ModelRef.name` = upstream model id, not the gateway alias (also in the schema / TS docs) | documentation | lab CR5 |
| §5.4 rounding: shortest decimal representation, half-up (`1150 ms` → `1.2 s`); ms/s chosen on the rounded ms; midpoint vectors; `contract/scripts/format-reference.mjs` | behaviour change of `format_value` (displayed strings only) | site CR, `.planning/decisions.md` |
| `CatalogEntry.summary: str \| None` (≤ 240), filled for all 9 lessons | additive field | site CR |
| §2.7 inline Markdown grammar (escapes, flat tokens, no nesting); `lesson_contract.markdown.parse_inline` + `contract/fixtures/markdown-vectors.json`; L14 ignores code spans | clarification, additive Python API; L14 relaxed | site CR |
| §5.1/§5.3 replay: jump = any non-adjacent navigation; links of exiting entities leave in the exit phase; tween from the displayed value, delta always against step N−1 | clarification | site CR |
| `Issue.severity` (`error \| warning`), `errors`/`warnings` filters; W1 `link_crosses_entity` warning; `check` exits 0 on warnings only | additive Python API, new warning | site CR |
