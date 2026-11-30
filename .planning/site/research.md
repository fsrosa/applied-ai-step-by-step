# Research: Site (player, renderer, launch)

Inputs: `AGENTS.md`, `.planning/lesson-contract/spec.md` (confirmed; §2 data model, §4 site consumption, §5 replay semantics are normative), `.planning/lesson-contract/research.md` (reference data model), `example-lesson.json`, `example-catalog.json`, and the reference app bundle (`https://designed-to-scale.vercel.app/`, `index-BjdPFbgR.js` ~790 KB, `index-D3X9mk_0.css` ~51 KB, fetched to `/tmp/dts/` and inspected with `rg` / `node`).

We copy the **interaction model only**. Palette, isometric look, outlines and component styling are out of scope (charter).

## 1. Reference interaction model (what the player does)

### 1.1 Shell and layout

Vanilla JS SPA; a single `#app` shell rendered once, then regions re-rendered on hash change.

```
topbar:  menu button (drawer) · brand · nav · search (⌘K) · language · theme toggle · credit
body:    sidebar (course tree)  |  main.sheet                       |  aside.rail
                                   lesson-head (crumb, title, tags,  |  guide card (step text)
                                   summary)                          |  goals card ("You'll learn")
                                   stage card: hud (metric chips),   |
                                   tools (fit/replay/pause/expand),  |
                                   canvas, legend                    |
                                   timeline card (stepper)           |
```

- Layout mode is chosen before first paint by an inline script and stored in `data-layout`: `desktop` (w ≥ 1200 and h ≥ 560), `tablet` (w ≥ 960 and h ≥ 600), else `stack`. Sidebar becomes an off-canvas drawer outside `desktop` (backdrop, Escape closes, focus returns to the menu button).
- CSS media queries only for `width ≤ 639px`, `≤ 380px`, `hover: none`, `prefers-reduced-motion`.
- Stage has a full-screen toggle (Escape exits) and pan/zoom with "Fit" (`0`).

### 1.2 Sidebar (catalog)

- Tracks ("modules") are collapsible sections: chevron, colour dot, `NN. Title`, `done/total` count. Only the current track is expanded; the current lesson is scrolled into view.
- Lesson rows: ready → link to `#/<lesson>/1`; not ready → non-link `<span title="Coming soon">` with a lock icon and dimmed style (`is-soon`). Done lessons get a check mark.
- A collapsible "Progress" block (x / total, bar, per-track checks). Progress, last position, recent lessons, theme are persisted in `localStorage` under a `sdt:` prefix.

### 1.3 Lesson header

Crumb `NN. Track / Lesson i of n`, `h1` title (auto-shrinks to fit one line), tags (minutes, level, step count), summary (one line, auto-shrinks).

### 1.4 Stepper ("timeline")

- Card titled "In this lesson" with `Step i of n`.
- A rail with a fill bar (`width = i/(n-1)`), an ordered list of buttons: numbered dot coloured by chapter + `short` label; `title` attribute = full step title. `is-current`, `is-done` classes. Tight mode when < 70 px per step (labels hidden).

### 1.5 Guide (step text)

- Meta row: `Step i / n` + chapter tag. Title (`h2`), body paragraphs, optional in-scene panel card, callout, `changes` list with `+ / ~ / −` markers.
- Nav: `Back` (disabled on first step) and a primary `Next` whose label becomes "Next lesson: …" on the last step (or a check when the course ends).
- Keyboard hint line: `← → step · R replay · Space pause`.
- Goals card: each goal gets a check once the current step index ≥ the goal's step.

### 1.6 Metric HUD

- One chip per lesson metric (label with icon + value). On step change numeric values tween from the previous value (900 ms, cubic ease-out, width also tweens); the chip pulses (`is-changed`) when the value changed; `data-level` from absolute thresholds (we replace this with delta classification, contract §5.3). `null` → `–`.

### 1.7 Keyboard, URL, gestures

- Global keydown (ignored when a dialog/menu is open or focus is in `input, textarea`): `ArrowRight` next, `ArrowLeft` previous (swapped in RTL), `R` replay, `0` fit, `Space` pause (preventDefault).
- State lives in the hash `#/<lesson>/<step>` (1-based), so each step change adds a history entry. Unknown step is clamped; unknown lesson falls back to the last visited one.
- Touch: horizontal swipe on the stage steps prev/next.
- Theme toggle uses the View Transitions API (circle reveal) unless reduced motion; theme applied pre-paint from `localStorage` to avoid a flash.

### 1.8 Renderer

- SVG markup built as strings; `requestAnimationFrame` loops for tweens and packets; no animation library. Phase timings (from `research.md` of the contract): exit 420 ms → move/update 820 ms → enter 680 ms (130 ms stagger) → links 560 ms → flows. Packets loop continuously while a step is visible and end with an "ok" or "fail" burst.

## 2. What we adopt, adapt, drop (site level)

| Reference | Ours | Why |
|---|---|---|
| Three-column shell (catalog, stage, guide) | **Adopt** | Proven reading flow: diagram centre, text right, catalog left. |
| Layout modes desktop / tablet / stack | **Adopt (CSS-only)** | Container/media queries; no pre-paint script needed for layout because Astro ships static HTML and CSS. |
| Hash routing `#/<lesson>/<n>` | **Adapt → real routes `/lessons/<id>` + `?step=<step-id>`** | Static pages per lesson (SEO, OG per lesson), step ids are stable anchors in the contract; ids survive step re-ordering, indexes do not. |
| History entry per step | **Adapt → `replaceState`** | Back button leaves the lesson instead of rewinding 8 steps. (Open question in spec.) |
| Pan/zoom + Fit (`0`) | **Drop** | Lab-authored grids are small (≤ 12×8); fit-to-width plus a full-screen view is enough. |
| Search (⌘K), languages, read-aloud, progress tracking | **Drop for v1** | 9 lessons do not need search; English only (charter); progress is noise for a portfolio. |
| Chapter-coloured stepper dots | **Adapt** | Chapters become labelled segments on a ruler-style stepper (our identity). |
| Absolute metric thresholds | **Drop → delta classification** | Contract §5.3. |
| Legend of packet kinds | **Adapt** | Small fixed legend for flow kinds (request, response, error, event), shown only for kinds present in the step. |
| Swipe on stage | **Adopt** | Mobile parity. |
| Space = pause globally | **Adapt** | Space activates focused buttons; we use `Space` only when focus is on the page body or the stage, and `P` anywhere. WCAG 2.2.2 requires a pause control for looping motion anyway. |

## 3. Animation approach (decision)

Options evaluated against: phase sequencing (exits → moves → enters → links → flows), links that must follow moving nodes, tokens sampled along multi-hop paths with ordered groups and looping, pause/replay, `prefers-reduced-motion`, deterministic unit tests, and the JS budget.

| Option | Verdict |
|---|---|
| **Motion (framer-motion) 14.x** | Rejected. Great for component enter/exit and springs, but our animation is a single coordinated timeline where link geometry depends on interpolated node positions and tokens follow derived polylines. We would still hand-write the timeline and use Motion only as a tween primitive, paying ~30–45 KB gz for it. Timelines inside Motion components are also awkward to unit-test without a DOM. |
| CSS transitions / Web Animations API on SVG groups | Rejected for the stage. Nodes would move but links (computed lines) would not follow without per-frame JS; tokens need path sampling anyway. Still used for UI chrome (chip pulse, hover, theme). |
| **Hand-rolled: pure samplers + one `requestAnimationFrame` clock** | **Chosen.** `planTransition(diff) → TransitionPlan` and `scheduleFlows(scene) → FlowSchedule` are pure; `sampleTransition(plan, t)` and `sampleFlows(schedule, t)` return a plain `Frame` (positions, opacities, token positions) for any `t`. A tiny clock hook advances `t` and renders. Unit tests assert frames at given times; reduced motion samples `t = end` once; pause freezes `t`; replay resets `t`. Zero dependencies. Same approach as the reference, but typed and tested. |

Rendering: React renders SVG from the `Frame`. During the transition (≤ ~1.2 s) the whole stage re-renders per frame (scenes are ≤ ~20 nodes, sub-millisecond). During flow loops only the token layer updates (memoised static layers); if profiling shows jank on low-end mobile, the token layer switches to ref-based attribute writes without changing the samplers.

## 4. Other technical findings

- **Versions (npm, 2026-11-30):** `astro` 7.4.x (engines `node >= 22.23.4`), `@astrojs/react` 7.1.x, `react` 19.3.x, `@astrojs/sitemap` 3.7.x, `vitest` 5.1.x, `@playwright/test` 1.65.x, `@axe-core/playwright` 4.14.x, `@lhci/cli` 0.16.x, `satori` 0.64.x, `@resvg/resvg-js` 2.6.x, `shiki` 4.6.x, `lucide-react` 1.84.x, `@vercel/analytics` 2.0.x, `@fontsource-variable/ibm-plex-sans` 5.3.x, `@fontsource/ibm-plex-mono` 5.3.x. Pin exact versions at implementation time.
- **Static output needs no Vercel adapter.** `output: 'static'` produces `dist/`; Vercel's Astro preset serves it. Skipping `@astrojs/vercel` keeps the build portable.
- **Monorepo on Vercel:** with Root Directory = `site`, files outside it are available during the build when "Include files outside the root directory in the Build Step" is enabled (project setting `sourceFilesOutsideRootDirectory`, default on). `ignoreCommand` must diff `../lessons` and `../contract` too, or lesson-only commits would skip deploys.
- **Reading files outside the Astro root:** `import.meta.glob('../../../lessons/*.json', { eager: true })` works at build; dev needs `vite.server.fs.allow: ['..']`. Glob gives HMR when the lab re-exports a lesson. Type-only imports from `../contract/ts` via tsconfig `paths` + Vite alias are erased at build.
- **OG images:** satori needs TTF/OTF/WOFF (not WOFF2) and no variable fonts: use static `@fontsource/ibm-plex-sans` WOFF files for OG only. Render at build in a static endpoint (`src/pages/og/[id].png.ts` with `getStaticPaths`).
- **Code highlighting:** Shiki at build time in the Astro page; highlighted HTML passed to the island as props, so no highlighter ships to the client. Theme via CSS variables so light/dark switch without re-highlighting.
- **Lighthouse SEO and preview builds:** preview builds must be `noindex`, which lowers the Lighthouse SEO score; CI audits a preview build with an explicit `NOINDEX=false` override.
- **Reference renderer is SVG strings + rAF**, confirming SVG is sufficient (no canvas/WebGL needed).
