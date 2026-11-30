# Todo: Site

Inside-out, phased. Each phase ends green (`npm run lint && npm run typecheck && npm test`) and is committed atomically by the orchestrator. Spec: `spec.md`; acceptance: `scenarios.md`.

## Preparation
- [x] Plan confirmed: questions resolved by `.planning/decisions.md` (`spec.md` §9), contract requests accepted (§8), grilled in `.planning/review-wave1.md`.
- [x] Verify the contract artifacts exist on `main`: `contract/ts/lesson.ts`, `contract/ts/catalog.ts`, `contract/fixtures/structured-outputs-tool-calling.example.json`, `contract/fixtures/format-vectors.json`, `lessons/catalog.json`; note the exact exported type names from `json2ts`.
- [x] Contract dependencies (owned by the contract agent; check before the dependent step): decimal-representation rounding in `format_value` + updated `format-vectors.json` (blocks 1.2 going green), `CatalogEntry.summary` in `contract/ts/catalog.ts` (blocks 4.6 summaries; render title-only until then), Markdown vectors fixture (blocks the vector part of 1.3).
- [x] Node 22 (`>= 22.23.4`, Astro 7 engines) and npm available; `site/.nvmrc`.

## Phase 0: Scaffold (no features)
- [x] `site/package.json` (exact pinned versions, `engines.node: "22.x"`), `astro.config.mjs` (static, React, `vite.server.fs.allow: [".."]`, `@contract` alias), `tsconfig.json` (strictest, `paths`, include `../contract/ts`), ESLint (typescript-eslint, astro, jsx-a11y, `no-restricted-imports` for `src/domain/**`), Prettier, Vitest (node for domain, jsdom for islands), Playwright config (preview server, 4 projects).
- [x] `src/styles/tokens.css`, `fonts.css`, `global.css` from `design.md`; empty `BaseLayout`; `npm run build` produces an empty home page.
- [x] `.gitignore` additions; `site/.env.example` (optional build variables, spec §3.6); `site/src/site.config.ts` (author, repo URL, licence); root `LICENSE` (MIT) if not present.

## Phase 1: Layer 1 derivers + unit tests (test first)
- [x] 1.1 `timing.ts`, `tokens.ts` + `tokens.test.ts` (CSS/TS parity, contrast table).
- [x] 1.2 `metrics.ts` (decimal-string rounding primitives `decimalOf` / `shiftDecimal` / `roundHalfUp` / `formatNumber`, formatting, exact decimal delta, classification, chip models, tween) + tests, including every vector in `contract/fixtures/format-vectors.json` (decimal-representation half-up: `1150 ms → 1.2 s`, `2650 ms → 2.7 s`).
- [x] 1.3 `markdown.ts` + tests (every vector in the contract's Markdown vectors fixture, plus fixture strings and edge cases).
- [x] 1.4 `catalog-nav.ts` (`contentModeFrom`, `buildNavigation`, `prevNext`, `lessonPosition`) + tests.
- [x] 1.5 `geometry.ts` (incl. `layoutWarnings`) + `label-fit.ts` + tests.
- [x] 1.6 `scene-diff.ts` + tests.
- [x] 1.7 `transition-plan.ts` (`planTransition`, `sampleTransition`) + tests.
- [x] 1.8 `flow-schedule.ts` (`scheduleFlows`, `sampleFlows`, `activeWire`, `sequenceItems`) + tests.
- [x] 1.9 `player.ts` (reducer, `resolveStepIndex`, `stepSearch`, `keyToAction`, `swipeToAction`, `goalsReached`) + tests.
- [x] 1.10 `scene-description.ts`, `lesson-meta.ts`, `og-scene.ts` + tests.
- [x] 1.11 `__fixtures__/builders.ts` with the variants listed in spec §4; every deriver test uses the example fixture or a builder, never empty arrays.
- [x] Coverage of `src/domain/**` ≥ 90% lines.

## Phase 2: Layer 2 orchestration
- [x] 2.1 `src/content/site-content.ts` (`getSiteContent`, `getLessonPageProps`) over a stubbed source; unit test lesson resolution order (lessons file before fixture) and preview-only fixtures.
- [x] 2.2 `src/player/usePlayer.ts`, `useStageClock.ts`, `useReducedMotion.ts`, `useInView.ts`, `useMetricTween.ts`; hook tests with fake timers / mocked rAF for pause, off-screen suspend, reduced motion.

## Phase 3: Layer 3 adapters
- [x] 3.1 `src/content/sources.ts` (glob lessons, catalog, and only `contract/fixtures/*.example.json`; `schema_version` gate; missing fixtures dir allowed; a test proves `format-vectors.json` is never loaded as a lesson).
- [x] 3.2 `src/content/highlight.ts` (Shiki CSS-variables theme from tokens).
- [x] 3.3 `src/lib/theme-init.ts` (inline pre-paint, default = system preference), `theme-toggle.ts`. No analytics.
- [x] 3.4 `src/og/render.ts` (satori + resvg, static Plex WOFF) and `og/[id].png.ts`, `og/default.png.ts`.

## Phase 4: Layer 4 UI
- [x] 4.1 Static shell: `BaseHead`, `SiteHeader`, `Wordmark` (mark + wordmark SVG), `Sidebar` + dialog drawer, `Footer`, `SkipLink`, `/404`.
- [x] 4.2 Diagram components: `Defs` (markers per link style), `icons.ts` (26 kinds; 5 custom glyphs), `EntityNode`, `LinkPath`, `GroupBox`, `FlowLayer`, `DiagramStage` (frame rendering, reduced-motion order markers, `<desc>`, text view), `StageToolbar`, `WireReadout`, `SequenceList`, `FlowLegend`. Component tests.
- [x] 4.3 `MetricHud`, `MetricChip` (tooltip button), component tests.
- [x] 4.4 `Stepper` (ruler with chapter segments), `GuidePanel` (`Inline`, `Callout`, `ChangesList`, `CodeBlock`, `InProduction`, `MeasurementLine`), `GoalsCard`, `MobileStepBar`, `ShortcutsDialog`, `LiveRegion`. Component tests.
- [x] 4.5 `LessonPlayer` island wiring + `/lessons/[id].astro` (`LessonHeader`, `PlaceholderBanner`, `ProvenanceCard`, `MetricDefinitions`, `LessonPager`, `NoscriptTranscript`, SEO).
- [x] 4.6 Home page (hero, static recap-scene preview, tracks grid with `CatalogEntry.summary` when present, measurement method) and `/about` (method, author block from `site.config.ts`, stack, colophon incl. Lucide ISC and Plex OFL, MIT licence); footer with author links and licence.
- [x] 4.7 `/dev/kitchen-sink` (preview only) with `src/dev/kitchen-sink.ts`; `layoutWarnings` overlay in preview.
- [x] 4.8 `robots.txt.ts`, sitemap (production only), `site.webmanifest`, favicon, generated apple-touch-icon.
- [x] 4.9 Design QA on the kitchen sink: both themes × 1440 / 1024 / 390 px; fix contrast/spacing.

## Phase 5: End-to-end, accessibility, performance
- [x] 5.1 Playwright specs from spec §4 (navigation, player, metrics table for all 8 steps, banner, theme, mobile, production smoke).
- [x] 5.2 `a11y.spec.ts` with axe on all pages, both themes.
- [ ] 5.2b Manual VoiceOver + NVDA + keyboard-only pass on one lesson.
- [x] 5.3 `scripts/check-budget.mjs` (gzip sizes per page vs spec §3.4) and `lighthouserc.json` (≥ 0.95 per category, `/` and lesson page).

## Phase 6: CI and deployment
- [x] 6.1 `.github/workflows/site.yml` (check, build, e2e, lighthouse) with path filters and npm cache.
- [ ] 6.2 `site/vercel.json` (written). Remaining, needs the user's `vercel login`: User runs `vercel login`; from the **repo root** the orchestrator runs `vercel link` / creates the project, sets Root Directory `site`, include files outside root, Node 22.x, framework Astro (dashboard or REST `PATCH /v9/projects/{id}`), `vercel git connect` to `fsrosa/applied-ai-step-by-step`, production branch `main`. Optionally set `PUBLIC_SITE_URL` to the `*.vercel.app` production URL (otherwise `VERCEL_PROJECT_PRODUCTION_URL` is used). Verify with `vercel project inspect`.
- [ ] 6.3 Verify: PR → preview deployment with preview content and `noindex`; lessons-only commit triggers a deploy; lab-only commit is skipped; a CLI production deploy from the repo root includes `lessons/`.
- [x] 6.4 Root `README.md` "Site" section; `Makefile` `site-dev`, `site-check` targets (coordinate with the contract's Makefile).
- [x] 6.5 Promote `architecture.md` to `docs/architecture/site/lesson-player.md`.

## Verification & Polish
- [x] Run the full suite: lint, typecheck, Vitest, both builds, Playwright, Lighthouse CI.
- [ ] Verify every acceptance item in `scenarios.md` (1–16) with the example fixture and builders.
- [ ] Run `/review-wap` (independent review against this plan).
- [ ] Launch checklist in `launch.md` (human decision to go live).
