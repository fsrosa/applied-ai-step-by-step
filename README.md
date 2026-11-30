# Applied AI, Step by Step

Interactive walkthroughs of applied AI engineering solutions: structured outputs, RAG, document ingestion, evals, observability, agents and production hardening. Each lesson is an animated diagram you step through, with metrics measured on real runs.

Work in progress.

## Lesson contract

`contract/` defines the lesson format shared by the lab (which measures real runs and exports `lessons/<id>.json`) and the site (which replays them). Pydantic models are the source of truth; JSON Schema and TypeScript types are generated from them. `make contract-gen` regenerates the schema and types, and `make contract-check` (also run in CI) runs the tests and linters, validates every file in `lessons/`, and fails if anything generated is stale. Requires `uv` and Node 22. Details: [docs/architecture/contract/lesson-contract.md](docs/architecture/contract/lesson-contract.md).

## Site

`site/` is the static Astro site that replays lesson JSON as animated, step-by-step diagrams (React island, no LLM calls, no analytics). Production builds publish only `ready` lessons; preview builds also route the contract fixtures and a `/dev/kitchen-sink` page. Requires Node 22 (`site/.nvmrc`).

- `make site-dev`: dev server with preview content on <http://localhost:4321>.
- `make site-build` / `make site-build-preview`: production build into `site/dist`, preview build into `site/dist-preview`.
- `make site-check`: lint, typecheck, unit and component tests, both builds and the bundle budget (also run in CI by `.github/workflows/site.yml`, with Playwright, axe and Lighthouse).
- `make site-e2e`: Playwright and axe against both builds (run the builds first).

Deploys to Vercel from the repo root with the project's Root Directory set to `site`. Details: [docs/architecture/site/lesson-player.md](docs/architecture/site/lesson-player.md). Code is MIT licensed ([LICENSE](LICENSE)).
