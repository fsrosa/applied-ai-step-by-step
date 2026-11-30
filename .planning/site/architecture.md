# Architecture: Site

Target state of `site/`. Promoted to `docs/architecture/site/lesson-player.md` when implemented.

## 1. Context: where the site sits in the monorepo

```mermaid
flowchart LR
  subgraph repo[Monorepo]
    lab["lab/ (Python)<br/>measures variants"]
    contract["contract/<br/>Pydantic → JSON Schema → TS types<br/>fixtures/*.example.json"]
    lessons["lessons/<br/>catalog.json + &lt;id&gt;.json"]
    site["site/ (Astro + React island)"]
  end
  lab -- "exports canonical JSON" --> lessons
  contract -- "validates (check in CI)" --> lessons
  contract -. "type-only import @contract/*" .-> site
  contract -. "fixtures (preview builds only)" .-> site
  lessons -- "read at build (import.meta.glob)" --> site
  site -- "static dist/" --> vercel[(Vercel CDN)]
  vercel --> reader([Reader: LinkedIn, interviewers])
```

The site never imports lab code and never calls an LLM. Its only inputs are `lessons/*.json`, `lessons/catalog.json`, `contract/ts/*.ts` (types) and, in preview builds, `contract/fixtures/*.example.json` (other files in `contract/fixtures/` are test vectors, used only by tests).

## 2. Build pipeline

```mermaid
flowchart TB
  env["Env: VERCEL_ENV, CONTENT_MODE, PUBLIC_SITE_URL,<br/>VERCEL_PROJECT_PRODUCTION_URL, NOINDEX"] --> mode["contentModeFrom()<br/>production | preview"]
  src["sources.ts (adapter)<br/>glob lessons, catalog, fixtures/*.example.json<br/>schema_version gate"] --> content["getSiteContent() (orchestration)"]
  mode --> content
  content --> nav["buildNavigation() (deriver)<br/>tracks, entries, routable ids"]
  nav --> pages
  subgraph pages[Static generation]
    home["/ (index.astro)"]
    lesson["/lessons/[id] × routable"]
    about["/about, /404"]
    og["/og/[id].png (satori + resvg)"]
    robots["/robots.txt, sitemap (production)"]
    dev["/dev/kitchen-sink (preview)"]
  end
  lesson --> shiki["highlight.ts (Shiki, build only)"]
  lesson --> seo["lessonSeo(), headlineDeltas()"]
  og --> thumb["sceneThumbnailSvg()"]
  pages --> dist["dist/ (HTML, CSS, island JS, PNG)"]
```

## 3. Layers inside `site/`

```mermaid
flowchart TB
  subgraph L4[Layer 4: Presentation]
    astro["Astro pages, layouts,<br/>static components (zero JS)"]
    island["LessonPlayer island (React)<br/>Stage · Chips · Stepper · Guide"]
  end
  subgraph L2[Layer 2: Orchestration]
    hooks["usePlayer · useStageClock ·<br/>useMetricTween · useReducedMotion · useInView"]
    sitecontent["getSiteContent · getLessonPageProps"]
  end
  subgraph L3[Layer 3: Adapters]
    sources["sources.ts (glob)"]
    hl["highlight.ts (Shiki)"]
    ogr["og/render.ts (satori/resvg)"]
    browser["theme toggle,<br/>history, rAF, matchMedia"]
  end
  subgraph L1[Layer 1: Pure derivers]
    d1["scene-diff · transition-plan ·<br/>flow-schedule · geometry"]
    d2["metrics · markdown ·<br/>scene-description · label-fit"]
    d3["catalog-nav · player (reducer, keys) ·<br/>lesson-meta · og-scene · tokens"]
  end
  astro --> sitecontent
  island --> hooks
  hooks --> L1
  hooks --> browser
  sitecontent --> sources
  sitecontent --> hl
  sitecontent --> L1
  ogr --> L1
```

Rule: business rules (replay semantics, formatting, classification, navigation, keyboard mapping) exist only in Layer 1. Hooks schedule and wire; components render frames and models.

## 4. Lesson page composition

```mermaid
flowchart TB
  page["/lessons/[id] (LessonLayout)"]
  page --> header["SiteHeader · Sidebar (dialog drawer &lt; 1200px)"]
  page --> lhead["LessonHeader (crumb, title, tags, summary)"]
  page --> banner["PlaceholderBanner (if placeholder)"]
  page --> player["LessonPlayer (client:load)"]
  page --> below["ProvenanceCard · MetricDefinitions · LessonPager"]
  page --> nos["NoscriptTranscript"]
  player --> hud["MetricHud → MetricChip × metrics"]
  player --> stage["DiagramStage"]
  player --> stepper["Stepper (ruler)"]
  player --> guide["GuidePanel (Inline, Callout, ChangesList,<br/>CodeBlock, InProduction, MeasurementLine)"]
  player --> goals["GoalsCard"]
  player --> mobile["MobileStepBar (&lt; 960px)"]
  player --> live["LiveRegion"]
  stage --> layers["Defs · GroupBox · LinkPath · EntityNode · FlowLayer"]
  stage --> tools["StageToolbar (replay, pause, expand) ·<br/>WireReadout · SequenceList · FlowLegend"]
```

## 5. Step change: runtime sequence

```mermaid
sequenceDiagram
  actor R as Reader
  participant P as usePlayer (reducer)
  participant U as URL (history)
  participant D as Derivers
  participant C as useStageClock (rAF)
  participant V as SVG / chips

  R->>P: → key / stepper click / swipe
  P->>P: playerReducer: index 2→3, instant=false, runId++
  P->>U: replaceState(?step=validate-and-retry)
  P->>D: diffScenes(scene2, scene3) → planTransition()
  P->>D: scheduleFlows(scene3.flows)
  P->>D: chipModels(lesson, 3)
  loop every frame until transition done
    C->>D: sampleTransition(plan, t)
    D-->>V: SceneFrame (nodes, links, groups)
    C->>V: metric tween values
  end
  loop while visible and not paused
    C->>D: sampleFlows(schedule, t mod cycle)
    D-->>V: TokenFrame[] (+ Wire readout)
  end
  P-->>R: LiveRegion "Step 4 of 8: …"
```

Deep link: on hydration `usePlayer` dispatches `go(index, "url")` → `instant: true` → plan has zero durations, flows start after 400 ms, chips show values and deltas vs the previous step without tweening.

## 6. Player state machine

```mermaid
stateDiagram-v2
  [*] --> Rendering: init / deep link (instant)
  Rendering --> Transitioning: go / next / prev / replay
  Transitioning --> Looping: plan done, step has flows
  Transitioning --> Idle: plan done, no flows
  Rendering --> Looping: flows present
  Rendering --> Idle: no flows
  Looping --> Transitioning: go / next / prev / replay
  Idle --> Transitioning: go / next / prev / replay
  Looping --> Paused: pause (button, P, Space on stage)
  Paused --> Looping: resume
  Looping --> Suspended: off-screen or tab hidden
  Suspended --> Looping: visible again
  note right of Paused: pause persists across step changes;\nreduced motion = transitions instant, flows static
```

## 7. Flow scheduling model

```mermaid
gantt
  dateFormat  x
  axisFormat  %L ms
  title Step "validate-and-retry" (orders 0..6, 1 hop each, 700 ms + 240 ms arrive, 80 ms gap)
  section order 0
  attempt-1 app→llm      :0, 940
  section order 1
  answer-1 llm→app       :1020, 1960
  section order 2
  validate-1 app→validator (error) :2040, 2980
  section order 3
  attempt-2 app→llm      :3060, 4000
  section order 4
  answer-2 llm→app       :4080, 5020
  section order 5
  validate-2 app→validator :5100, 6040
  section order 6
  call app→tool          :6120, 7060
  section loop
  pause then repeat      :7060, 8260
```

## 8. Content modes

```mermaid
flowchart LR
  e{"CONTENT_MODE set?"} -- yes --> m1[use it]
  e -- no --> d{"astro dev?"}
  d -- yes --> pv[preview]
  d -- no --> v{"VERCEL_ENV"}
  v -- "production or unset" --> pr[production]
  v -- "preview / development" --> pv
  pr --> prr["ready lessons only · sitemap · indexable · no analytics"]
  pv --> pvr["ready + coming_soon with file/fixture · Fixtures track ·<br/>kitchen sink · noindex · PREVIEW pill"]
```

## 9. Deployment and CI

```mermaid
flowchart LR
  dev[Push / PR] --> gha["GitHub Actions site.yml<br/>check → build → e2e, lighthouse"]
  dev --> vc["Vercel Git integration<br/>root dir site/, files outside root included"]
  vc --> ign{"ignoreCommand:<br/>site, lessons, contract/ts, contract/fixtures changed?"}
  ign -- no --> skip[skip build]
  ign -- yes --> b["npm ci && npm run build"]
  b -- "VERCEL_ENV=preview" --> prev[Preview URL: preview content, noindex]
  b -- "VERCEL_ENV=production (main)" --> prod[Production URL: ready lessons]
```

## 10. Boundaries and invariants

- `site/src/domain/**` imports nothing from React, Astro, DOM or Node; only `@contract/*` types and sibling derivers. Enforced by an ESLint `no-restricted-imports` rule.
- Islands never read files or env; everything arrives as serialisable props.
- One island per lesson page; home, about and 404 ship no framework JS.
- Colours come only from CSS custom properties (`tokens.css`); SVG uses `var(--…)` so theme switches need no re-render.
- All times come from `timing.ts`; tests pin behaviour to those constants.
