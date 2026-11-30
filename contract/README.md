# lesson-contract

The only boundary between `lab/` (produces measured lessons) and `site/` (replays them).

- `src/lesson_contract/` — Pydantic models (source of truth), validation rules, schema generation, `lesson-contract` CLI, authoring helpers for the lab.
- `schema/` — generated JSON Schema. Do not edit.
- `ts/` — generated TypeScript types (`ts/lesson.ts`, `ts/catalog.ts`). Do not edit.
- `fixtures/` — example lesson with placeholder numbers, kept valid by the tests.

Regenerate with `make contract-gen`; validate with `make contract-check` (both from the repo root).
Full reference: `docs/architecture/contract/lesson-contract.md`.
