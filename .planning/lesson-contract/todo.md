# Todo: Lesson Contract

## Preparation
- [x] Run `/grill-plan-wap` on this folder; resolve the decisions in `spec.md` §10, then set `state: confirmed`.
- [x] Verify local toolchain: `uv --version`, Python ≥ 3.12, Node 22, `npm --version`.
- [x] Scaffold `contract/` with `uv init --package --name lesson-contract` (src layout), add `pydantic>=2.9,<3`; dev deps `pytest`, `jsonschema`, `ruff`, `mypy`.
- [x] Add `contract/package.json` with `json-schema-to-typescript` pinned to an exact version and the `gen:ts` script; commit `package-lock.json`.
- [x] Update `.gitignore` for `contract/node_modules/`, `.venv/`, `__pycache__/` (already covered by existing generic patterns).

## Implementation Steps (Inside-Out)

### 1. Layer 1: models and derivers (test-first)
- [x] `issues.py`: `Issue(code, path, message)` and code constants from spec §3.
- [x] `models.py`: enums and models from spec §2 with field constraints; `extra="forbid"`, `frozen=True`, `json_schema_serialization_defaults_required=True`.
- [x] `conftest.py`: `minimal_lesson()` builder (3 steps: problem, technique, recap) and mutation helpers.
- [x] `rules.py` lesson rules with tests, one test group per code: L1–L11, L14–L17, L19–L22.
- [x] Wire `Lesson` `model_validator(mode="after")` to `lesson_issues`; test that all issues are reported together (Scenario 2).
- [x] `rules.py` catalog rules (C1) and `repository_issues` (C2–C4, X3, X4) with tests (Scenario 6).
- [x] `canonical_json` / `is_canonical` with round-trip tests (Scenario 8).
- [x] `schema_gen.py`: `build_schemas()` with property-title stripping, `$id`, `$schema`, sorted keys; tests for determinism and no per-property titles (Scenario 7).
- [x] `authoring.py`: thin constructors for the lab, tested by rebuilding the example's first step.

### 2. Layer 2: orchestration
- [x] `check.py`: `run_check(lessons_dir, schema_dir, today)`; parse errors collected per file; schema freshness (G1).
- [x] `fmt.py`: `run_fmt(lessons_dir)` rewrites valid non-canonical files only.
- [x] `test_check.py` with temp trees: valid, orphan file, stale schema, non-canonical, malformed JSON, ready placeholder.

### 3. Layer 3: adapters
- [x] `fs.py`: list `lessons/*.json`, read text, write schema files (UTF-8, trailing newline).

### 4. Layer 4: entrypoints and generated artifacts
- [x] `cli.py`: `lesson-contract schema --out`, `check --lessons --schema`, `fmt <dir>`; exit 1 on issues; one line per issue.
- [x] Generate `contract/schema/lesson.schema.json`, `contract/schema/catalog.schema.json`.
- [x] Generate `contract/ts/lesson.ts`, `contract/ts/catalog.ts`; inspect output: no `?:`, no per-property aliases, string-literal unions for enums.
- [x] Root `Makefile`: `contract-gen`, `contract-check`.
- [x] `.github/workflows/contract.yml`: setup uv + Node 22, `npm --prefix contract ci`, `make contract-check`.

### 5. Seed data
- [x] Copy `.planning/lesson-contract/example-lesson.json` to `contract/fixtures/structured-outputs-tool-calling.example.json`; run `fmt`; test it validates through models and generated JSON Schema (Scenario 1).
- [x] Create `lessons/catalog.json` from `.planning/lesson-contract/example-catalog.json` (all `coming_soon`).

## Verification & Polish
- [x] `uv run --project contract ruff check` and `mypy --strict` clean.
- [ ] `make contract-check` green locally and in CI. (Green locally from a clean tree; CI runs on first push.)
- [x] Break each rule once by hand on a copy of the fixture and confirm the expected code (Scenarios 2, 3, 6, 9, 10).
- [x] Verify all scenarios in `scenarios.md` (contract side; the site-side banner criterion stays open).
- [x] Promote `architecture.md` + spec §5 to `docs/architecture/contract/lesson-contract.md`.
- [x] README paragraph on the contract and commands.
- [ ] Run `/review-wap`.
