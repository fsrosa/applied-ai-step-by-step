---
state: confirmed
complexity: complex
ticket: N/A
branch: main
---

# Specification: Site (lesson player, diagram renderer, launch)

Companion files: `research.md` (reference interaction model, animation decision), `design.md` (design system "Trace"), `architecture.md` (diagrams), `scenarios.md` (acceptance), `todo.md` (phased checklist), `launch.md` (launch checklist + LinkedIn outline).

Normative upstream: `.planning/decisions.md` (binding; wins over this plan), `.planning/lesson-contract/spec.md` (state confirmed), §2 data model, §4 site consumption, §5 replay semantics. This plan changes nothing in `contract/` or `lessons/`; requests are listed in §8.

## 1. Summary & Goals

`site/` is a static Astro site with React islands that **replays** lesson JSON produced by the lab. It renders the catalog (tracks, lessons, coming-soon entries), and for each lesson an interactive player: stepper, animated SVG diagram on the lab-authored grid, metric chips with deltas, step text, callouts, code, "In production" notes and provenance.

Goals:
1. **Faithful replay** of contract §5: snapshot diff with ordered phases, ordered and looping flows, metric tween + delta classification + formatting, optional blocks, placeholder banner, catalog statuses.
2. **Developable and demoable with zero ready lessons**: preview builds route `coming_soon` lessons that have a file, fall back to `contract/fixtures/*.json`, and expose a dev kitchen-sink page.
3. **Own visual identity** ("Trace", `design.md`): precise, technical, calm; nothing borrowed from the reference's look.
4. **Launch quality**: WCAG 2.2 AA, Lighthouse ≥ 95 in every category on home and lesson pages, OG image per lesson, sitemap, CI, Vercel deploy from the monorepo to `*.vercel.app`. No analytics of any kind.
5. **Inside-out, tested**: every rule in pure TS derivers with Vitest; components with Testing Library; flows end-to-end with Playwright against the example fixture.

Non-goals (v1): search, i18n, progress tracking, comments, live LLM calls, any backend or serverless function, pan/zoom, auto-layout, runtime re-validation of lessons (the site trusts `lesson-contract check`, contract §4).

## 2. Layered Architecture Plan (Inside-Out)

All paths are repo-root relative. New files only (nothing exists under `site/` yet). Contract types are imported type-only: `import type { Lesson, Scene, Entity, Flow, MetricDef, Step } from "@contract/lesson"` and `import type { Catalog, Track, CatalogEntry, LessonStatus } from "@contract/catalog"` (tsconfig `paths` + Vite alias to `../contract/ts/*`). These names match the generated `contract/ts/lesson.ts` (also `Layout`, `Link`, `Group`, `Badge`, `Callout`, `Change`, `CodeSnippet`, `Measurement`, `Provenance`, `EntityKind`, `EntityStatus`, `FlowKind`, `LinkStyle`, `LinkArrow`, `MetricFormat`, `Better`, `Chapter`) and `contract/ts/catalog.ts`. Both files export `Id`; import it from one module only.

### Layer 1: Derivers (pure, `site/src/domain/`, zero DOM / I/O, Vitest)

Shared timing constants live in `site/src/domain/timing.ts` (values from `design.md` §6): `EXIT_MS 200`, `UPDATE_MS 360`, `ENTER_MS 280`, `ENTER_STAGGER_MS 50`, `ENTER_STAGGER_CAP_MS 300`, `LINK_MS 280`, `HOP_MS 700`, `HOP_MIN_MS 350`, `HOP_MAX_MS 2200`, `HOP_REF_MS 500`, `ARRIVE_MS 240`, `GROUP_GAP_MS 80`, `LOOP_PAUSE_MS 1200`, `FIRST_FLOW_DELAY_MS 400`, `METRIC_TWEEN_MS 600`.

1. **`site/src/domain/geometry.ts`**
   - `gridGeometry(layout: Layout): GridGeometry` → `{ cols, rows, cellW: 200, cellH: 120, pad: 24, nodeW: 168, nodeH: 64, width, height }` (viewBox size).
   - `cellCenter(geo, col, row): Point`; `nodeRect(geo, center: Point): Rect`.
   - `linkSegment(geo, a: Point, b: Point): { from: Point; to: Point }`: straight line between centres clipped to both node rectangles (works for interpolated centres during moves).
   - `pointAlong(seg, fraction): Point`; `perpendicularOffset(seg, units): Point`.
   - `groupRect(geo, memberCells: {col,row}[]): Rect` bounding cells inset 8.
   - `layoutWarnings(scene, geo): LayoutWarning[]`: a link whose segment intersects a third entity's node rect (`link_crosses_entity`), a link label that overlaps a node (`label_overlaps_entity`). Shown only in dev/preview (overlay + console), never blocks a build.
2. **`site/src/domain/scene-diff.ts`**
   - `diffScenes(prev: Scene | null, next: Scene): SceneDiff`. `prev === null` → everything `entered`. Entities by id: `exited`, `entered`, `updated` (with `changes: ("position" | "label" | "sublabel" | "status" | "badges")[]`), `unchanged`. Links by id: `exited` (including every link whose endpoint exited), `entered`, `updated` (`style | label | arrow | endpoints`), `unchanged`. Groups by id: `exited | entered | updated (label | members) | unchanged`. Badge comparison is by value (text + tone, in order). Kind never changes (rule L16), so it is not compared.
3. **`site/src/domain/transition-plan.ts`**
   - `planTransition(diff, geo, timing, opts: { instant: boolean }): TransitionPlan`: per element track `{ id, layer, from, to, startMs, durationMs, easing }`. Phase order per contract §5.1: exits (entities, exiting links, exiting groups) → updates/moves (entities, groups) → enters (entities staggered by reading order row-major, groups) → link enters/updates → `flowsStartMs`. Empty phases collapse to 0 ms. `instant` → every track has `durationMs 0` and `flowsStartMs = FIRST_FLOW_DELAY_MS`.
   - `sampleTransition(plan, tMs): SceneFrame` → `{ entities: EntityFrame[] (id, center, opacity, scale, data, isNew), links: LinkFrame[] (id, from, to, opacity, drawn 0..1, data), groups: GroupFrame[] (id, rect, opacity, data) }`. Links are recomputed from the interpolated entity centres, so they follow moving nodes. Exited elements are present until their track ends, then dropped.
4. **`site/src/domain/flow-schedule.ts`**
   - `hopDuration(flow, timing): number` = `HOP_MS`, or `clamp(HOP_MS × √(duration_ms / HOP_REF_MS), HOP_MIN_MS, HOP_MAX_MS)` when `duration_ms` is set (visual speed only; real value still shown in the Wire readout).
   - `scheduleFlows(flows, timing): FlowSchedule`: group by `order` ascending (gaps allowed); flows in a group start together; a flow's duration = hops × `hopDuration`; group end = slowest flow end + `ARRIVE_MS`; next group starts at previous end + `GROUP_GAP_MS`; `cycleMs` = last group end + `LOOP_PAUSE_MS`. Empty flows → `cycleMs 0` (no loop).
   - `sampleFlows(schedule, tMs, centres: Map<id, Point>, geo): TokenFrame[]`: `t mod cycleMs`; each active flow yields `{ flowId, kind, point, angle, phase: "travel" | "arrive" | "fail", label }`; `error` flows end in `fail` on the last path entity; `request | response | event` end in `arrive`. Opposite-direction tokens concurrently on the same link get ±4 perpendicular offset.
   - `activeWire(schedule, tMs): Flow[]`: flows whose group is currently playing (for the Wire readout, max 2 shown).
   - `sequenceItems(scene): SequenceItem[]`: `{ order, ordinal, pathLabels: string[], kind, label, payload }` sorted by order then declaration, for the Sequence list and screen readers.
5. **`site/src/domain/metrics.ts`** (contract §5.3, §5.4; locale fixed to `en-US` so build and client agree)
   - **Byte-for-byte parity with the contract.** The contract ships the normative formatter `format_value` in `contract/src/lesson_contract/formatting.py` and a shared golden set `contract/fixtures/format-vectors.json` that both sides test against. **Rounding rule (`.planning/decisions.md`): round the decimal representation half-up**, so `1150 ms → 1.2 s` and `2650 ms → 2.7 s`, as a human would. Concretely: take the shortest round-trip decimal string of the stored number (JS `String(v)`, which equals Python `repr(v)`; expand exponent forms such as `1e-7` and `1.5e+21`), apply the format's scaling **as a decimal shift on that string** (× 100 for percent = shift the point two places right; ÷ 1000 for seconds = three places left), then round the digit string half-up (ties away from zero) to the target decimals. No float multiplication or division before rounding, no `toFixed` (it rounds the binary value: `(1.15).toFixed(1) === "1.1"`), no `Intl.NumberFormat`. Thousands grouped with `,` on the integer part; the `duration_ms` threshold is on the **raw** value (`value < 1000` → ms, so `999.6` p0 → `1,000 ms`). The vectors win over this prose: if the contract's implementation scales before taking the decimal representation, follow the vectors and report the mismatch (contract request in §8).
   - `decimalOf(value): DecimalString` (shortest round-trip digits + exponent), `shiftDecimal(d, places)`, `roundHalfUp(d, precision): string`, `formatNumber(value, precision, shift = 0): string` (comma grouping + sign; `−0` after rounding prints `0`): the single rounding primitive for values and deltas. Pure string arithmetic, no dependency.
   - `formatMetricValue(def, value: number | null): string`: `null` → `—`; `percent` → `formatNumber(v, precision, +2)%`; `duration_ms` → raw `< 1000` → `formatNumber(v, precision) ms`, else `formatNumber(v, 1, −3) s`; `usd` → `$` + `formatNumber(v, precision)`; `integer` / `decimal` → `formatNumber(v, precision)` + ` unit` when `unit` is not null.
   - `metricDelta(def, prev: number | null, next: number | null, isFirstStep: boolean): MetricDelta | null` → `{ raw, direction: "up" | "down" | "none", classification: "improved" | "regressed" | "unchanged" }`; `null` when first step or either value null. `raw` is computed by **decimal subtraction of the two decimal representations** (so `0.12 → 0.015` is exactly `−0.105`, i.e. `−10.5 pp`, not `−0.10499999999999998`). Classification strictly from the sign of the exact `raw` and `better` (§5.3).
   - `formatMetricDelta(def, delta): string`: signed with `+` / U+2212 `−`; `percent` → percentage points (`+7 pp`); `duration_ms` like values; `usd` → `+$0.40`; integer/decimal without unit; a non-zero raw delta that rounds to zero at the metric's precision renders `≈0` (classification colour kept); exact zero → `0`.
   - `chipModels(lesson, stepIndex): ChipModel[]`: one per declared metric in order, with `value`, `display`, `delta` (vs `stepIndex − 1` in reading order, also on deep links and jumps), `deltaDisplay`, `srText` (e.g. `Parse failures 1.5%, down 10.5 percentage points, improved`), `measurement`.
   - `tweenNumber(from, to, t): number` (cubic ease-out). Tween origin is the value currently displayed (equals the previous step's value on adjacent navigation; see §8 CR2).
6. **`site/src/domain/markdown.ts`**: `parseInline(src): InlineNode[]` for the contract's restricted subset. Node types `text | code | strong | em | link`. The contract's shared inline Markdown vectors fixture (accepted in `.planning/decisions.md`; requested name `contract/fixtures/markdown-vectors.json`, §8) is the golden set; every vector is a test case. Grammar (documented in the file header and in tests, and the proposal for the contract wording): code spans first (content literal); links `[text](https://…)` only with `https://` targets, otherwise literal; `**strong**` and `*em*` with flanking rules (opener followed by non-space, closer preceded by non-space), nestable inside each other and inside link text; unmatched markers stay literal; no escapes; raw `<` is plain text (React escapes output; nothing is ever injected as HTML).
7. **`site/src/domain/catalog-nav.ts`**
   - `contentModeFrom(env: { CONTENT_MODE?: string; VERCEL_ENV?: string; isDev: boolean }): "production" | "preview"`: explicit `CONTENT_MODE` wins; else `isDev` → preview; else `VERCEL_ENV === "production"` or unset → production; any other `VERCEL_ENV` (preview, development) → preview.
   - `buildNavigation(catalog, available: Map<id, { source: "lessons" | "fixture"; title }>, mode): Navigation` → tracks `{ number: "01", id, title, summary, entries: NavEntry[] }`, `NavEntry { id, title, status, href: string | null, tag: "coming_soon" | "preview" | null }`, plus `routable: string[]` in flattened catalog order. Production: `href` only for `ready` entries with a lesson file. Preview: also `coming_soon` entries with a lesson file or a same-id fixture (`tag: "preview"`); fixtures whose id is not in the catalog are appended as a preview-only track `Fixtures`.
   - `prevNext(nav, id)`, `lessonPosition(nav, id) → { trackNumber, trackTitle, index, of }`.
8. **`site/src/domain/player.ts`**
   - `resolveStepIndex(lesson, search: string): number`: `?step=<step-id>` → its index; missing/unknown → 0.
   - `stepSearch(lesson, index): string`: `""` for index 0, else `?step=<id>`.
   - `playerReducer(state, action): PlayerState` with `PlayerState { index, from: number | null, instant: boolean, runId: number, paused: boolean }` and actions `go(index, source)`, `next`, `prev`, `first`, `last`, `togglePause`, `replay`. Rules: out-of-range ignored; `go` from `url | init` → `instant: true`; `replay` re-runs `index − 1 → index` (instant if index 0) and bumps `runId`; navigation never clears `paused` (the reader chose it; scenario 9).
   - `keyToAction(input: { key, altKey, ctrlKey, metaKey, targetIsEditable, focusOnStageOrBody, dialogOpen }): Action | null`: `ArrowRight` next, `ArrowLeft` prev, `Home` first, `End` last, `r/R` replay, `p/P` pause, `Space` pause only when `focusOnStageOrBody`, `?` shortcuts dialog; nothing when a modifier is held, focus is in an editable field, or a dialog is open.
   - `swipeToAction(dx, dy): Action | null` (|dx| ≥ 48 and |dx| > 2|dy|).
   - `goalsReached(lesson, index): boolean[]`: goal reached when the current index ≥ index of its step.
9. **`site/src/domain/scene-description.ts`**: `describeScene(scene): string` for the diagram's accessible description, e.g. `5 components. User, client. App, service, FastAPI, active. json.loads, validator, error, badge "12% fail". … Connections: User to App, both directions. App to json.loads, "parse". Groups: none.` Plus `describeStatusChanges(diff): string` used in the polite live region (`Added Tool shortlist. Pydantic now warning.`).
10. **`site/src/domain/label-fit.ts`**: `fitLabel(text, maxWidth, fontSize, face: "sans" | "mono"): { text, truncated }` using a per-face average glyph-width table (Plex Mono 0.6 em exact; Plex Sans table by character class).
11. **`site/src/domain/lesson-meta.ts`**: `headlineDeltas(lesson, max = 2)` (first declared metrics with a non-null value on the first measured step and on the last step), `lessonSeo(lesson, position, siteUrl): SeoModel` (title `"{title} · Applied AI, Step by Step"`, description = summary, canonical, OG image path, JSON-LD `LearningResource` with `dateModified = provenance.run_date`, `educationalLevel = level`, `timeRequired = PT{minutes}M`), `labCommitUrl(provenance, repoUrl): string | null` → `${repoUrl}/commit/${lab_commit}` (null for placeholder or all-zero commits). `repoUrl` comes from `site/src/site.config.ts` (`https://github.com/fsrosa/applied-ai-step-by-step`, public repo).
12. **`site/src/domain/og-scene.ts`**: `sceneThumbnailSvg(scene, layout, palette): string`: cards + lines only, for OG images.
13. **`site/src/domain/tokens.ts`**: palette objects for light/dark (mirror of `tokens.css`) + `contrastRatio(a, b)`; used by OG rendering and the contrast test.

### Layer 2: Orchestration

Client (React hooks, `site/src/player/`):
- `usePlayer(lesson)`: `useReducer(playerReducer)`; on mount reads `location.search` → `go(index, "url")` in a layout effect; writes `stepSearch` with `history.replaceState` on every index change; listens to `popstate`; wires `keyToAction` on `window` keydown and `swipeToAction` on the stage.
- `useStageClock({ plan, schedule, paused, reducedMotion, visible })`: single `requestAnimationFrame` loop producing `{ transitionT, flowT }`; stops when the transition is done and there are no flows, when paused, when off-screen (`IntersectionObserver`) or the tab is hidden; reduced motion → samples transition end once and does not advance flows.
- `useReducedMotion()` (matchMedia subscription), `useInView(ref)`.
- `useMetricTween(chips, runId, reducedMotion)`: tweens displayed numbers from the currently displayed values.

Build-time (Astro, `site/src/content/`):
- `getSiteContent(): SiteContent` (memoised): resolves mode with `contentModeFrom`, loads sources (Layer 3), builds `Navigation`, returns `{ mode, noindex, catalog, nav, lessonsById }`. Lesson resolution: `lessons/<id>.json` first, then a fixture with the same `lesson.id` (preview only).
- `getLessonPageProps(id)`: lesson + Shiki HTML per step + `prevNext` + `lessonPosition` + `lessonSeo`.

### Layer 3: Side Effects & Adapters

- `site/src/content/sources.ts`: `import.meta.glob` (eager, JSON) over `../../../lessons/*.json` (excluding `catalog.json`), `../../../lessons/catalog.json`, and **`../../../contract/fixtures/*.example.json` only**. `contract/fixtures/` also holds test-vector files (`format-vectors.json`, the Markdown vectors) that are arrays, not lessons; globbing `*.json` would feed them to the lesson loader and fail the `schema_version` gate. Casts to contract types at this boundary. Fails the build loudly if `catalog.json` is missing or any document has `schema_version !== 1` (version gate, not validation). Missing `contract/fixtures/` is allowed.
- `site/src/content/highlight.ts`: Shiki (build only) with a CSS-variables theme derived from Trace tokens; returns HTML per `step.id`.
- `site/src/og/render.ts`: satori + `@resvg/resvg-js`, static Plex Sans WOFF fonts, template from `design.md` §9.
- `site/src/lib/theme-init.ts` (inlined pre-paint script; default follows `prefers-color-scheme`, decided) and `site/src/lib/theme-toggle.ts` (≈ 20 lines, vanilla, `aai:theme`).
- `site/src/site.config.ts`: constants, not env: site name, author block (`Fabrício Rosa`, GitHub `https://github.com/fsrosa`, LinkedIn `https://www.linkedin.com/in/f-rosa`), repo URL `https://github.com/fsrosa/applied-ai-step-by-step`, licence `MIT`.
- No analytics: no `@vercel/analytics`, no Speed Insights, no third-party scripts, no cookies (decided).

### Layer 4: Presentation & UI

Routes (`build.format: "file"`, `trailingSlash: "never"`, Vercel `cleanUrls`):

| Route | Source | JS |
|---|---|---|
| `/` | `site/src/pages/index.astro`: hero (wordmark, one-paragraph intro, CTA to first routable lesson or "first lessons coming soon"), static SVG preview of the first routable lesson's recap scene (server-rendered `DiagramStage` without hydration), tracks grid (each entry shows `CatalogEntry.summary` when non-null, title only otherwise), "How the numbers are measured" (models via a gateway, small honest samples with `n` shown, budget-bounded runs), footer | theme toggle only |
| `/lessons/<id>` | `site/src/pages/lessons/[id].astro`, `getStaticPaths` over `nav.routable` (may be empty) | `LessonPlayer` island (`client:load`) |
| `/about` | `site/src/pages/about.astro`: method (lab, LiteLLM, Langfuse, datasets, provenance), author block (from `site.config.ts`: name, GitHub, LinkedIn; initials, no photo), stack, colophon (fonts Plex OFL, Lucide ISC), licence MIT for code and content | theme toggle only |
| `/404` | `site/src/pages/404.astro` | — |
| `/og/<id>.png`, `/og/default.png` | `site/src/pages/og/[id].png.ts`, `default.png.ts` (static endpoints) | — |
| `/robots.txt` | `site/src/pages/robots.txt.ts` (production: allow + sitemap; preview: disallow all) | — |
| `/dev/kitchen-sink` | `site/src/pages/dev/[page].astro`, paths only in preview mode | island |

Static components (`site/src/components/*.astro`): `BaseHead` (meta, OG, JSON-LD, fonts preload, theme-init), `SiteHeader` (wordmark, drawer button, preview pill, theme toggle), `Sidebar` (tracks/entries from `Navigation`; `<dialog>` drawer below 1200 px), `LessonHeader` (crumb `01 · Foundations / Lesson 1 of 3`, title, tags, summary), `PlaceholderBanner`, `ProvenanceCard` (models, datasets with licence + link, run date, lab commit link, notes), `MetricDefinitions`, `LessonPager` (prev/next cards), `NoscriptTranscript` (all steps' titles and bodies inside `<noscript>`), `Wordmark`, `Footer` (author name with GitHub and LinkedIn links, "Code and content: MIT" linking to `LICENSE` in the repo, source link), `SkipLink`. `ProvenanceCard` shows each model's role and upstream id (`ModelRef.name`, e.g. `deepseek-v4.1-flash`), each dataset's name, licence, link, pinned `revision` (short form, full value in `title`) and `sample_size`, plus run date, lab commit and notes.

Island (`site/src/islands/`): `LessonPlayer.tsx` composes `MetricHud` + `MetricChip`, `DiagramStage` (`diagram/Defs`, `GroupBox`, `LinkPath`, `EntityNode`, `FlowLayer`, `icons.ts`, `StageToolbar` with replay/pause/expand, `WireReadout`, `SequenceList`, `FlowLegend`), `Stepper` (ruler), `GuidePanel` (`Inline`, `Callout`, `ChangesList`, `CodeBlock` with pre-highlighted HTML, `InProduction`, `MeasurementLine` with trace link), `GoalsCard`, `MobileStepBar`, `ShortcutsDialog`, `LiveRegion`. Props: `{ lesson, codeHtml: Record<string, string>, pager: { prev, next }, position }`.

Server render: the island is SSR'd at build with step 0. A deep link (`?step=`) switches to the target step instantly in a layout effect after hydration; until then step 0 is visible (documented trade-off; no hidden content, so LCP is unaffected).

## 3. Cross-cutting Decisions

### 3.1 Content modes

| | production (`VERCEL_ENV=production`, local `npm run build`) | preview (dev, Vercel preview deploys, `npm run build:preview`) |
|---|---|---|
| Routable lessons | `ready` only | `ready` + `coming_soon` with file or same-id fixture + extra fixtures |
| Placeholder banner | if `provenance.placeholder` (never expected; C2) | as data says (fixture shows it) |
| `/dev/kitchen-sink` | absent | present |
| Indexing | indexable, sitemap | `noindex` meta + disallow robots, no sitemap (overridable with `NOINDEX=false` for Lighthouse CI) |
| Header | — | `PREVIEW` pill |
| Analytics | none (decided) | none |

With zero ready lessons, production still builds: the home page shows every lesson as coming soon and no `/lessons/*` pages exist.

### 3.2 Replay semantics (contract §5) mapping

| §5 rule | Implementation |
|---|---|
| 5.1 snapshot diff + phases, deep link renders directly | `diffScenes` → `planTransition` (`instant` for `url`/`init`); jumps via stepper animate a single diff from the on-screen step to the target, never intermediate steps |
| 5.2 flows by order, loop, success/failure markers, `duration_ms` scaling | `scheduleFlows` / `sampleFlows`, constants in `timing.ts` |
| 5.3 chips, tween, delta vs previous reading-order step, classification | `chipModels`, `metricDelta`, `useMetricTween` |
| 5.4 formatting | `formatMetricValue` (+ `formatMetricDelta`, site-defined) |
| 5.5 optional blocks hidden, placeholder banner | `GuidePanel` conditionals, `PlaceholderBanner` |
| 5.6 catalog statuses | `buildNavigation` + `Sidebar` / home tracks |

### 3.3 Accessibility (WCAG 2.2 AA)

- Landmarks: header, `nav` (catalog), `main`, `aside` (guide); skip link to main.
- Stepper: `nav aria-label="Lesson steps"`, `ol` of buttons, `aria-current="step"`, accessible name `Step 3 of 8: JSON mode: always valid JSON, not always your JSON`.
- Diagram: `<figure>` with `<svg role="img" aria-labelledby="stage-title stage-desc">`; `<desc>` = `describeScene(scene)`; a visible "Text view" toggle reveals the same description plus the Sequence list. Step body text remains the primary explanation.
- Live region (polite): `Step 3 of 8: <title>. <describeStatusChanges>`; metric chips expose `srText`, not announced on every step.
- Motion: pause control (WCAG 2.2.2), `prefers-reduced-motion` static mode (`design.md` §6), off-screen/hidden-tab pause.
- Colour never alone (glyph/shape/line style); contrast table enforced by test; focus ring 2 px accent; targets ≥ 24 px (44 px on the mobile step bar).
- Keyboard: all controls reachable; shortcuts never fire in editable fields or with modifiers; `?` dialog lists them; drawer is a modal `<dialog>` with focus return.
- External links (trace, datasets) open in a new tab with visually hidden "(opens in a new tab)".

### 3.4 Performance budget (enforced by Lighthouse CI + a bundle-size check script)

| Metric | Budget |
|---|---|
| Lighthouse (mobile, simulated) performance / a11y / best practices / SEO | ≥ 95 each, home and lesson page |
| JS on lesson page (gzip) | ≤ 110 KB total (React 19 + island) |
| JS on home / about | ≤ 3 KB (theme toggle only) |
| CSS per page (gzip) | ≤ 20 KB |
| Fonts | ≤ 3 WOFF2 files, ≤ 110 KB total, body face preloaded |
| HTML of lesson page (gzip) | ≤ 60 KB (lesson JSON + highlighted code as island props) |
| LCP / CLS / INP | < 2.0 s / < 0.02 / < 150 ms |
| Stage frame time during flows | ≤ 4 ms scripting per frame on a 4× CPU-throttled desktop profile |

### 3.5 SEO

Per page: title, meta description, canonical (absolute, from `PUBLIC_SITE_URL`), Open Graph (`og:type` `website` for home, `article` for lessons, `og:image` 1200×630 with alt), Twitter `summary_large_image`, JSON-LD (`WebSite` + `Person` on home, `LearningResource` per lesson). `@astrojs/sitemap` with `lastmod = run_date` for lessons, production only. `NoscriptTranscript` gives crawlers and no-JS readers the full lesson text.

### 3.6 Deployment (Vercel, static)

- Hosting: `*.vercel.app` (decided; no custom domain). The user runs `vercel login`; the orchestrator creates the project with the CLI.
- Vercel project: Root Directory `site`, "Include files outside the root directory in the Build Step" **enabled** (needed for `../lessons`, `../contract`), Node 22.x (from `engines`), Framework preset Astro, production branch `main`, GitHub repo `fsrosa/applied-ai-step-by-step` connected (`vercel git connect`) so pushes deploy.
- **CLI pitfall:** `vercel` uploads the directory it runs in. Running `vercel deploy` from `site/` uploads only `site/`, so `../lessons` and `../contract` are missing and the build fails (or, worse, builds with no lessons). Every CLI command (`vercel link`, `vercel deploy`, `vercel pull`) runs from the **repo root**, with the project's Root Directory set to `site`. Root Directory and "include files outside root" are project settings, not `vercel.json` keys: set them when creating the project (dashboard, or the REST API `PATCH /v9/projects/{id}` with `rootDirectory: "site"`, `sourceFilesOutsideRootDirectory: true`, `nodeVersion: "22.x"`, `framework: "astro"`), then verify with `vercel project inspect`.
- `site/vercel.json`:
  ```json
  {
    "$schema": "https://openapi.vercel.sh/vercel.json",
    "framework": "astro",
    "installCommand": "npm ci",
    "buildCommand": "npm run build",
    "outputDirectory": "dist",
    "cleanUrls": true,
    "trailingSlash": false,
    "ignoreCommand": "git diff --quiet HEAD^ HEAD -- . ../lessons ../contract/ts ../contract/fixtures",
    "headers": [
      { "source": "/_astro/(.*)", "headers": [{ "key": "Cache-Control", "value": "public, max-age=31536000, immutable" }] },
      { "source": "/(.*)", "headers": [
        { "key": "X-Content-Type-Options", "value": "nosniff" },
        { "key": "Referrer-Policy", "value": "strict-origin-when-cross-origin" },
        { "key": "Permissions-Policy", "value": "camera=(), microphone=(), geolocation=()" }
      ] }
    ]
  }
  ```
- `npm run build` reads `VERCEL_ENV` through `contentModeFrom`, so production deploys build production content and preview deploys build preview content with no extra config.
- Build-time env (all optional; documented in `site/.env.example`, not the root `.env`, because Vite loads `.env` files from `site/` and the root file holds lab secrets): `PUBLIC_SITE_URL` (canonical origin; if unset, `astro.config.mjs` uses `https://${VERCEL_PROJECT_PRODUCTION_URL}` (a Vercel system variable), then `http://localhost:4321`), `CONTENT_MODE` (`production | preview` override), `NOINDEX` (`false` for Lighthouse CI on preview builds). Author, repo URL and licence are constants in `site/src/site.config.ts`, not env. No analytics variable.
- No adapter, no functions, no edge middleware.

### 3.7 CI (`.github/workflows/site.yml`)

Triggers: push/PR touching `site/**`, `lessons/**`, `contract/ts/**`, `contract/fixtures/**`, the workflow. `defaults.run.working-directory: site`, Node 22 with npm cache on `site/package-lock.json`. Independent of `.github/workflows/contract.yml` (which owns contract validity and generated-file freshness; the site never re-runs it).

| Job | Steps |
|---|---|
| `check` | `npm ci` → `npm run lint` (ESLint + Prettier check) → `npm run typecheck` (`astro check` + `tsc --noEmit`) → `npm test` (Vitest unit + component, coverage report for `src/domain/**`, threshold 90% lines) |
| `build` | production build → assert no `/dev/` output and sitemap present → preview build → bundle-size check (`scripts/check-budget.mjs`) → upload `dist-preview` artifact |
| `e2e` (needs build) | `npx playwright install --with-deps chromium webkit` → serve preview artifact (`astro preview`) → Playwright projects: desktop Chromium, mobile Chromium (Pixel 7), mobile WebKit (iPhone 14), plus a `production` project against the production build (catalog-only smoke) → upload report on failure |
| `lighthouse` (needs build) | preview build with `NOINDEX=false` → `lhci autorun` on `/` and `/lessons/structured-outputs-tool-calling` with assertions ≥ 0.95 per category |

## 4. Testing & Verification Strategy

### Unit tests (Vitest, `site/src/domain/*.test.ts`, business language)

- `scene-diff.test.ts`: `a component that disappears exits together with its connections`; `a component that changes cell moves instead of re-entering`; `a status change is an update, not a new component`; `badge order changes count as an update`; `first render enters everything`.
- `transition-plan.test.ts`: `exits finish before anything moves`; `links appear only after new components are in place`; `a step with only metric changes starts flows immediately`; `deep links render the final frame at time zero`; `links follow a moving component mid-transition` (sample at 50%).
- `flow-schedule.test.ts`: `flows with the same order travel together`; `the next order waits for the slowest flow of the previous one`; `order gaps do not add waiting time`; `the sequence loops after a pause`; `an error token stops at the last component with a failure marker`; `a measured 40 ms hop is clamped to the minimum visual speed`; `opposite tokens on the same link do not overlap`; `a step without flows does not loop`.
- `metrics.test.ts`: **every vector in `contract/fixtures/format-vectors.json`** (golden parity with the Python formatter), plus readable cases: `0.015` percent p1 → `1.5%`; `1180` ms → `1.2 s`; `1150` ms → `1.2 s` and `2650` ms → `2.7 s` (decimal-representation half-up); `1.005` usd p2 → `$1.01`; `0.145` percent p1 → `14.5%`; `999` ms → `999 ms`; `999.6` ms p0 → `1,000 ms`; `0.31` usd p2 → `$0.31`; `1450` integer `tokens` → `1,450 tokens`; `1e-7` usd p6 → `$0.000000`; `null` → `—`); deltas: `0.12 → 0.015` percent reads `−10.5 pp` exactly; `fewer parse failures is an improvement`, `higher latency is a regression`, `no delta on the first step`, `no delta when the previous step was not measured`, `a deep link compares with the step just before, not the last viewed`, `percent deltas read in percentage points`, `a tiny change that rounds to zero still shows as approximately zero`.
- `markdown.test.ts`: every vector in the contract's Markdown vectors fixture, plus fixture strings (`*"Cheapest flight…"*`, `**12%**`, `` `response_format={"type": "json_object"}` ``), `p95 < 2 s` stays text, `2.5x` and `a * b` stay literal, non-https links stay literal, bold inside link text, unclosed `**` literal, code spans protect `*`.
- `catalog-nav.test.ts`: `production shows coming-soon lessons but does not link them`; `preview links a coming-soon lesson when its fixture exists`; `fixtures outside the catalog get their own preview track`; `prev/next skips lessons that are not routable`; `with no ready lessons production has no lesson pages`; mode resolution table.
- `player.test.ts`: reducer transitions, replay semantics, pause persists, `keyToAction` ignores modifiers/editable/dialog, Space only on stage/body, `resolveStepIndex` unknown id → 0, goals reached.
- `scene-description.test.ts`, `label-fit.test.ts`, `lesson-meta.test.ts` (headline deltas skip null first steps; placeholder commit → no link), `og-scene.test.ts` (well-formed SVG, one rect per entity).
- `tokens.test.ts`: `tokens.css` and `tokens.ts` agree; every pair in `design.md` §2.3 meets its threshold in both themes.

### Component tests (Vitest + Testing Library + jsdom, `site/src/islands/**/*.test.tsx`)

`MetricChip` (classification class, glyph, sr text), `Stepper` (aria-current, click → go), `GuidePanel` (optional blocks hidden for nulls, trace link only when set), `Inline` (renders nodes, no HTML injection), `DiagramStage` with reduced motion (one `<g>` per entity, link style classes, order markers instead of tokens, `<desc>` text), `LessonPlayer` (keyboard → step change, replaceState called with `?step=`).

### End-to-end (Playwright, `site/tests/e2e/`, against the preview build with the example fixture)

`navigation.spec.ts` (home → lesson; sidebar coming-soon entries are not links; prev/next), `player.spec.ts` (→/← keys, stepper click, deep link `?step=tool-sprawl` renders step 6 with delta vs step 5, unknown step falls back to step 1, Back button leaves the lesson, replay, pause), `metrics.spec.ts` (with `reducedMotion: "reduce"`: chip texts per step for all 8 steps match a table derived from the fixture), `banner.spec.ts` (placeholder banner visible), `theme.spec.ts` (toggle persists across reload, no flash: `data-theme` set before first paint), `mobile.spec.ts` (drawer opens/closes with focus return, swipe steps, sticky step bar), `a11y.spec.ts` (`@axe-core/playwright` zero serious/critical on home, lesson, about, 404, both themes), `production.spec.ts` (production build: home lists all lessons as coming soon, `/lessons/structured-outputs-tool-calling` is 404, `/dev/kitchen-sink` is 404, sitemap excludes lessons).

### Realistic seed data

- `contract/fixtures/structured-outputs-tool-calling.example.json` (8 steps, 6 metrics, retry loop, tool loop, `duration_ms` 40, a group, a `trace_url`, placeholder provenance) and `lessons/catalog.json` (9 entries, 4 tracks, all `coming_soon`).
- `site/src/domain/__fixtures__/builders.ts`: minimal valid lesson builder + variants the example lacks: null metrics on the first step, an entity that moves cells, an entity that exits, a `broken` link with an `error` flow then a fallback `request` (lesson 8 pattern), equal-order fan-out (lesson 2), `event` flows on `dashed` links (lesson 5), 12×8 grid, 12 steps, 8 metrics.
- `site/src/dev/kitchen-sink.ts`: a typed `Lesson` that exercises all 26 entity kinds, 5 statuses, 5 badge tones, 4 link styles, 3 arrow modes, 4 flow kinds, groups entering/leaving, moves, callout kinds, every code language; rendered at `/dev/kitchen-sink` (preview only) for design QA.

### Manual / visual QA

Kitchen-sink review in both themes at 1440, 1024, 390 px; reduced-motion pass; VoiceOver (Safari) and NVDA (Firefox) pass over one lesson; keyboard-only pass.

## 5. Files Impacted

**Files to modify**
- `README.md`: "Site" section (dev, preview mode, fixtures, test, build, deploy, env vars).
- `.gitignore`: `.vercel/` (CLI runs from the repo root, so the link folder is at the root), `site/playwright-report/`, `site/test-results/`, `site/.lighthouseci/`, `site/coverage/`.
- `Makefile` (exists): add `site-dev` (`npm --prefix site run dev`) and `site-check` (`npm --prefix site ci` + lint + typecheck + test + build), same `.PHONY` / `## help` conventions; do not touch `contract-*`, `infra-*` or `lab-*` targets.
- The root `.env.example` is not touched by the site (see §3.6).

**Files to create** (all under `site/` unless noted)
- Repo root: `LICENSE` (MIT, "Copyright (c) 2026 Fabrício Rosa"; covers code and content, decided). Owned by this plan because the footer and about page link to it; create it in Phase 0 if no other plan has.
- `site/.env.example` (§3.6 variables, all optional).
- Config: `package.json` (`engines.node: "22.x"`, `license: "MIT"`, scripts `dev`, `build`, `build:preview`, `preview`, `lint`, `typecheck`, `test`, `test:e2e`, `lhci`), `package-lock.json`, `.nvmrc`, `astro.config.mjs` (static, `site`, React, sitemap filtered to production, `vite.server.fs.allow: [".."]`, alias `@contract`), `tsconfig.json` (extends `astro/tsconfigs/strictest`, `paths`, includes `../contract/ts`), `vitest.config.ts`, `playwright.config.ts`, `lighthouserc.json`, `eslint.config.js`, `.prettierrc`, `vercel.json`, `scripts/check-budget.mjs`.
- Domain: `src/domain/{timing,geometry,scene-diff,transition-plan,flow-schedule,metrics,markdown,catalog-nav,player,scene-description,label-fit,lesson-meta,og-scene,tokens}.ts` + tests + `src/domain/__fixtures__/builders.ts`.
- Player hooks: `src/player/{usePlayer,useStageClock,useReducedMotion,useInView,useMetricTween}.ts`.
- Content/adapters: `src/content/{sources,site-content,highlight}.ts`, `src/og/render.ts`, `src/lib/{theme-init,theme-toggle}.ts`, `src/site.config.ts`.
- UI: `src/layouts/{BaseLayout,LessonLayout}.astro`, `src/components/*.astro` (list in §2 Layer 4), `src/islands/LessonPlayer.tsx` and children (list in §2 Layer 4), `src/islands/diagram/*`, `src/styles/{tokens,global,fonts}.css`, `src/dev/kitchen-sink.ts`.
- Pages: `src/pages/{index,about,404}.astro`, `src/pages/lessons/[id].astro`, `src/pages/og/[id].png.ts`, `src/pages/og/default.png.ts`, `src/pages/robots.txt.ts`, `src/pages/dev/[page].astro`.
- Public: `public/favicon.svg`, `public/site.webmanifest` (apple-touch-icon generated at build).
- Tests: `tests/e2e/*.spec.ts`.
- Repo: `.github/workflows/site.yml`; `docs/architecture/site/lesson-player.md` (promoted from `architecture.md` on implementation).

## 6. Design System (summary; full spec in `design.md`)

**"Trace"**: lessons as instrument readings. Cool graphite neutrals, one cobalt "Signal" accent (`#1F5BD6` light / `#6B9DFF` dark), semantic colours for improved (`#137A3A` / `#4CC383`), regressed (`#B4231B` / `#FF7B70`), warning (`#A35A00` / `#F2B142`), response tokens teal (`#0A7468` / `#3CC4B2`); all text pairs ≥ 4.5:1, graphics ≥ 3:1 (table in `design.md` §2.3). IBM Plex Sans Variable + IBM Plex Mono, self-hosted. Monochrome Lucide-based icons (+5 custom). Schematic nodes on a dot grid, shape-coded flow tokens, instrument-style metric chips (value glyph + good/bad colour), ruler stepper with chapter segments. Calm motion (≤ ~1.2 s transitions, one easing family), full reduced-motion alternative. Mark "the step trace" (a three-step polyline ending in an accent node) + wordmark `Applied AI, step by step`.

## 7. Launch

See `launch.md` for the launch checklist and the LinkedIn post outline.

## 8. Contract Change Requests

All four were accepted in `.planning/decisions.md`; the contract owner implements them. None blocks Phase 0–1 except where noted in `todo.md`.

1. **CR1 Inline Markdown grammar + shared vectors** (accepted). The grammar in §2 item 6 is the proposal for the contract §2 wording. Requested fixture name: `contract/fixtures/markdown-vectors.json` (array of `{ case, input, expected }` where `expected` is the node tree), matching `format-vectors.json`. The site globs only `*.example.json` as lessons, so any vectors file name is safe for the loader.
2. **CR2 Replay wording** (accepted, no schema change). (a) §5.1 "jumping to step N renders N's snapshot directly": in-lesson jumps animate one diff from what is on screen to N, never intermediate steps; "no animation" only for deep links and first render. (b) Links whose endpoints exit disappear in the exit phase. (c) On a non-adjacent jump, values tween from the value on screen while the delta still uses step N−1. (d) **Rounding: decimal-representation half-up** (decided: `1150 ms → 1.2 s`, `2650 ms → 2.7 s`), pinned by `format-vectors.json`; the contract switches `format_value` and the vectors accordingly. Request: state in §5.4 that scaling (× 100, ÷ 1000) happens **on the decimal representation**, not in float before taking it, and add vectors that distinguish the two (`0.145` percent at precision 0 → `15%` under decimal scaling vs `14%` under float scaling; `1.005` usd → `$1.01`; `1150`/`2650` ms; `1e-7` usd at precision 6).
3. **CR3 Layout lint for straight links** (accepted as a **warning-level** `check` only). The site keeps its preview-only `layoutWarnings` overlay.
4. **CR4 `CatalogEntry.summary: str | None`** (accepted, additive). Home and sidebar cards show it when non-null.

## 9. Resolved Questions (`.planning/decisions.md`, 2026-11-30)

1. **Domain:** `*.vercel.app`; canonical origin from `PUBLIC_SITE_URL` or Vercel's `VERCEL_PROJECT_PRODUCTION_URL`.
2. **Author block:** Fabrício Rosa, GitHub https://github.com/fsrosa, LinkedIn https://www.linkedin.com/in/f-rosa; initials marker, no photo. Repo is public, so lab commit links and "view source" work.
3. **Design:** "Trace" approved; default theme follows the system preference.
4. **Step URLs:** `?step=<id>` with `replaceState`.
5. **Analytics:** none.
6. **Launch gate:** the system is done when all 9 lessons are `ready` with real measured numbers and the site is deployed. Production deploys may happen earlier (they show only `ready` lessons, the rest as coming soon); the public announcement (`launch.md` §2) waits for the gate.
7. **Licence:** MIT for code and content; `LICENSE` at the repo root.
8. **Vercel:** the user runs `vercel login`; the orchestrator creates and configures the project from the repo root (§3.6).

## 10. Decisions Taken (revisit candidates)

1. Astro static output, no Vercel adapter; React only inside one lesson-player island.
2. Hand-rolled rAF clock + pure samplers; no Motion dependency (`research.md` §3).
3. Real routes per lesson + `?step=<step-id>`; deep link renders instantly after hydration.
4. Content modes `production | preview` derived from `VERCEL_ENV`; fixtures and kitchen sink only in preview.
5. Site trusts `lesson-contract check`; only a `schema_version` gate at build.
6. Shiki at build; highlighted HTML passed as props.
7. OG images generated at build with satori + resvg.
8. Percent deltas shown in percentage points; value glyph for direction, colour for good/bad.
9. Pause persists across steps; `Space` only on stage/body, `P` anywhere.
10. No search, progress, i18n or pan/zoom in v1.
11. Decimal-representation half-up rounding in pure string arithmetic; deltas by exact decimal subtraction.
12. No analytics, no cookies, no third-party scripts.
13. Fixtures loaded as lessons only from `contract/fixtures/*.example.json`.
14. Vercel CLI always runs from the repo root; Root Directory `site`.
