# Scenarios: Lesson Contract

## Scenario 1: The lab exports a valid lesson and the site can replay it
**Given:** The lab has measured all step variants of a lesson and builds the lesson with the contract's Python models.
**When:** It writes `lessons/<id>.json` and the contract check runs.
**Then:** The check passes, the file is in canonical form, and the site's TypeScript types describe every field in it with no optional (`undefined`) fields.

### Acceptance Criteria
- [x] The 8-step "Structured outputs & tool calling" example fixture builds through the models and round-trips byte-identically.
- [x] The same fixture validates against the generated JSON Schema (models and schema agree).
- [x] The generated TypeScript has no `?:` properties and exposes `Lesson`, `Step`, `Scene`, `Entity`, `Link`, `Flow`, `MetricDef`, `Provenance`, `Catalog`.

## Scenario 2: The lab cannot construct a broken scene
**Given:** A lab author writes a step where a flow travels from the app to a tool that has no link, or a link points at an entity that does not exist.
**When:** The lesson model is constructed.
**Then:** Construction fails with a message naming the step, the flow or link, and the missing piece, before any file is written.

### Acceptance Criteria
- [x] A flow between two unlinked components fails with `flow_no_link` and a path like `steps[4].scene.flows[2].path[1]`.
- [x] A link to a non-existent component fails with `link_unknown_entity`.
- [x] Two components placed in the same grid cell fail with `entity_cell_collision`; a component outside the grid fails with `entity_out_of_bounds`.
- [x] Reusing a component id with a different kind in a later step fails with `entity_kind_changed`.
- [x] All issues in a lesson are reported together, not just the first one.

## Scenario 3: Every step reports every declared metric
**Given:** A lesson declares six metrics.
**When:** A step omits one metric, or adds an undeclared one.
**Then:** Validation fails with `metric_values_mismatch`. A step that explicitly sets a metric to `null` (not measured yet) is valid and the site shows `—` with no delta.

### Acceptance Criteria
- [x] Missing metric key fails; extra metric key fails; explicit `null` passes.
- [x] A percentage above 100% (value > 1) or any negative value fails with `metric_value_invalid`.
- [x] A step with measured numbers but no `measurement` (variant and sample size) fails with `measurement_missing`.

## Scenario 4: The reader sees whether each change helped or hurt
**Given:** Step 3 has latency 1,240 ms and step 4 has 1,310 ms, with latency declared `better: down`; success rate goes 79% → 87% with `better: up`.
**When:** The reader advances from step 3 to step 4 (or deep-links straight to step 4).
**Then:** Latency shows +70 ms as a regression, success rate shows +8 points as an improvement, values animate from the previous step's numbers.

### Acceptance Criteria
- [x] Spec §5 defines delta and classification precisely enough for the site to implement and unit-test without asking the lab.
- [x] Deep-linking to a step computes deltas against the immediately preceding step.

## Scenario 5: Components persist and animate between steps
**Given:** The LLM component appears in step 1 at the same id in every step; a "Tool shortlist" component first appears in step 7; the schema component changes label from "5 tool schemas" to "48 tool schemas".
**When:** The reader moves between steps.
**Then:** The site animates the LLM as the same object (update, not re-enter), the shortlist enters, the relabelled component updates in place, and removed components exit.

### Acceptance Criteria
- [x] Replay semantics (§5.1) specify exit → update/move → enter → links → flows.
- [x] Flows with equal `order` play together; higher orders play after; the sequence loops while the step is shown.

## Scenario 6: Unfinished lessons appear as "coming soon"
**Given:** The catalog lists 9 lessons in 4 tracks; only some have files.
**When:** The check runs and the site builds the sidebar.
**Then:** Entries marked `coming_soon` without a file pass the check and appear as non-navigable "coming soon"; `ready` entries link to their lesson.

### Acceptance Criteria
- [x] A `ready` entry whose file is missing or invalid fails with `ready_lesson_invalid`.
- [x] A `ready` entry whose lesson has `placeholder: true` provenance fails with `ready_lesson_invalid`.
- [x] A lesson file that is not listed in the catalog fails with `orphan_lesson_file`.
- [x] A catalog title that differs from the lesson file's title fails with `catalog_title_mismatch`.
- [x] Duplicate track or lesson ids fail with `duplicate_catalog_id`.

## Scenario 7: A contract change without regeneration is caught in CI
**Given:** Someone adds a field to the Python models but forgets to regenerate the JSON Schema or the TypeScript types.
**When:** CI runs `make contract-check`.
**Then:** CI fails, naming the stale schema or the TypeScript diff.

### Acceptance Criteria
- [x] Stale `contract/schema/*.json` fails the Python check with `schema_stale`.
- [x] Stale `contract/ts/*.ts` fails via `git diff --exit-code` after regeneration.
- [x] Generating twice in a row produces byte-identical files.

## Scenario 8: Hand edits stay reviewable
**Given:** Someone hand-edits a lesson file (reorders keys, drops a `null` field, changes indentation).
**When:** The check runs.
**Then:** It fails with `not_canonical` and suggests `lesson-contract fmt`; after `fmt` the check passes and the diff only shows the intended content change.

### Acceptance Criteria
- [x] `fmt` rewrites only valid, non-canonical files and leaves invalid files untouched with their issues reported.

## Scenario 9: Every number on the site is auditable
**Given:** A reader or interviewer wants to know where "Correct calls 88%" came from.
**When:** They open the lesson's provenance and the step's details.
**Then:** They see model names by role, dataset name, license and URL, run date, lab commit, and the step's variant and sample size; a Langfuse trace link appears only when the step has one.

### Acceptance Criteria
- [x] Provenance requires at least one model and one public dataset with license and https URL.
- [x] A run date in the future fails with `run_date_in_future`.
- [x] A `trace_url` that is not https fails with `trace_url_scheme`; a `null` trace URL is valid.
- [ ] Placeholder provenance is visibly flagged on the site (spec §5.5). (Specified; verified when the site is built.)

## Scenario 10: Lesson narrative follows problem → technique → recap
**Given:** A lesson's steps carry chapters.
**When:** The check runs.
**Then:** It fails if the lesson does not open with a problem, close with a recap, keep recaps at the end, or include at least one technique. Trade-off steps may appear anywhere in between.

### Acceptance Criteria
- [x] Each of the four ordering violations produces `chapter_order` with the offending step.
- [x] A lesson without any "In production" text fails with `missing_in_production`.
- [x] Raw HTML in body text fails with `raw_html`; `p95 < 2 s` does not.
