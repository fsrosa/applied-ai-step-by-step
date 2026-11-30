# Site and lesson player

The site (`site/`) is a static Astro build that replays lesson JSON from `lessons/` as an animated diagram you step through. It never calls an LLM and never imports the lab; its only input is the lesson contract (`contract/ts` types, `contract/fixtures`, `lessons/*.json`, `lessons/catalog.json`). Plan: [.planning/site/](../../../.planning/site/spec.md).

## Layers

```mermaid
flowchart LR
    subgraph build["Build time (Astro, Node)"]
        sources["content/sources.ts<br/>glob lessons + fixtures"]
        sitecontent["content/site-content.ts<br/>mode, nav, routable lessons"]
        highlight["content/highlight.ts<br/>shiki, dual theme"]
        pages["pages/*.astro<br/>home, lesson, about, 404, dev"]
        og["og/render.tsx<br/>satori + resvg PNGs"]
        sources --> sitecontent --> pages
        highlight --> pages
        sitecontent --> og
    end

    subgraph domain["src/domain (pure TS, Vitest)"]
        nav["catalog-nav"]
        metrics["metrics<br/>decimal half-up"]
        md["markdown<br/>flat inline tokens"]
        diff["scene-diff"]
        plan["transition-plan"]
        sched["flow-schedule"]
        geo["geometry, label-fit,<br/>stage-focus"]
        player["player reducer,<br/>keys, swipe, goals"]
    end

    subgraph island["Browser: LessonPlayer island (React 19)"]
        hooks["player/ hooks<br/>usePlayer, useStageClock,<br/>useMetricTween, useReducedMotion"]
        stage["islands/diagram<br/>DiagramStage → StageCanvas (SVG)"]
        parts["islands/player<br/>Stepper, GuidePanel, GoalsCard,<br/>MetricHud, MobileStepBar"]
        hooks --> stage
        hooks --> parts
    end

    sitecontent --> domain
    pages -- "lesson JSON + highlighted code as props" --> island
    island --> domain
```

- **Domain** (`src/domain/`) holds every decision as a pure function with tests: which lessons are routable in each content mode, how a step's scene differs from the previous one, the phased transition plan (exits, then moves, then enters, then links, then flows), the flow schedule (orders travel together, loop after a pause, error tokens stop at the failing hop), metric formatting and deltas, the Markdown subset, and the player state machine.
- **Player hooks** (`src/player/`) bind the domain to React: the reducer, the `?step=` URL sync, a single `requestAnimationFrame` clock per stage, metric tweening, and visibility/reduced-motion signals.
- **Rendering** (`src/islands/diagram/`) is a stateless SVG renderer. `StageCanvas` draws a frame sampled from the transition plan and flow schedule at the clock's time; there is no animation library.

## Content modes

`contentModeFrom` reads `CONTENT_MODE`, then `VERCEL_ENV`. Production builds publish only `ready` lessons from `lessons/`, so with no ready lessons the site is the home, about and 404 pages plus OG images, sitemap and robots. Preview builds (`npm run build:preview` into `dist-preview/`, or any non-production Vercel deploy) also route contract fixtures and `/dev/kitchen-sink`, and are `noindex` unless `NOINDEX=false`.

## Replay semantics

- Stepping forward to the adjacent step animates the transition; jumping to a non-adjacent step, a deep link, or reduced motion renders the final frame at once.
- Metric deltas always compare a step with the step before it (N−1), never with the step last viewed.
- Flows loop while the stage is visible and the page is in the foreground. Pause, Replay and Text view (a hop-by-hop list) are on the stage toolbar.
- Keyboard: ←/→ step, Home/End first/last, P (or Space with focus on the stage) pause, R replay, ? shortcuts. Swipe on the stage on touch devices.
- Each step's text, metrics and goals stay available without JavaScript through `NoscriptTranscript`.

## Verification

| Command (in `site/`)                      | What it checks                                                                                                 |
| ----------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `npm run lint` / `npm run typecheck`      | ESLint (incl. jsx-a11y), Prettier, `astro check`, `tsc`                                                        |
| `npm test`                                | Vitest: domain derivers (contract format and Markdown vectors included) and island component tests             |
| `npm run build` / `npm run build:preview` | Production and preview builds                                                                                  |
| `npm run budget`                          | gzip JS/CSS/HTML per page and font weight against spec §3.4                                                    |
| `npm run test:e2e`                        | Playwright on desktop Chromium, mobile Chromium, mobile WebKit and a production smoke project, with axe checks |
| `npm run lhci`                            | Lighthouse CI on `/` and the lesson page, ≥ 0.95 per category (run on a `NOINDEX=false` preview build)         |

E2E and Lighthouse serve builds with `scripts/serve.mjs` (clean URLs, real 404 status) because `astro preview` allows only one instance at a time.
