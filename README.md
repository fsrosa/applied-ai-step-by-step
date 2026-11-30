# Applied AI, Step by Step

Interactive walkthroughs of applied AI engineering solutions: structured outputs, RAG, document ingestion, evals, observability, agents and production hardening. Each lesson is an animated diagram you step through, with metrics measured on real runs.

Work in progress.

## Lesson contract

`contract/` defines the lesson format shared by the lab (which measures real runs and exports `lessons/<id>.json`) and the site (which replays them). Pydantic models are the source of truth; JSON Schema and TypeScript types are generated from them. `make contract-gen` regenerates the schema and types, and `make contract-check` (also run in CI) runs the tests and linters, validates every file in `lessons/`, and fails if anything generated is stale. Requires `uv` and Node 22. Details: [docs/architecture/contract/lesson-contract.md](docs/architecture/contract/lesson-contract.md).
