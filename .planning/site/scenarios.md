# Scenarios: Site

Seed data unless stated otherwise: the example lesson `structured-outputs-tool-calling` (8 steps: Prompt & pray, JSON mode, Strict schema, Validate & retry, Tool calling, Tool sprawl, Shortlist, Recap; 6 metrics; placeholder provenance) served from `contract/fixtures/` in a **preview** build, and the v1 catalog (9 lessons in 4 tracks, all `coming_soon`).

Key values used below (from the fixture):

| Step | Parse failures | Correct calls | Latency p50 | Tokens / request | Cost / 1k | LLM calls |
|---|---|---|---|---|---|---|
| 1 Prompt & pray | 12.0% | 61% | 1.2 s | 610 tokens | $0.31 | 1.00 calls |
| 2 JSON mode | 1.5% | 68% | 1.2 s | 640 tokens | $0.32 | 1.00 calls |
| 5 Tool calling | 0.0% | 89% | 2.2 s | 1,450 tokens | $0.71 | 2.10 calls |
| 6 Tool sprawl | 0.0% | 78% | 2.7 s | 4,900 tokens | $2.12 | 2.40 calls |
| 7 Shortlist | 0.0% | 88% | 2.3 s | 1,620 tokens | $0.79 | 2.10 calls |

## Scenario 1: A visitor lands on the home page with no ready lessons

**Given:** a production build and a catalog where every lesson is `coming_soon`.
**When:** the visitor opens `/`.
**Then:** they see the wordmark, a one-paragraph introduction, the four tracks numbered 01–04 with all nine lessons marked "Coming soon", and a "How the numbers are measured" section. No lesson is clickable and the call to action reads that the first lessons are coming soon.

### Acceptance Criteria
- [ ] All 9 lesson titles appear under the right track in catalog order.
- [ ] Coming-soon entries are not links and are announced as "coming soon" to screen readers.
- [ ] `/lessons/structured-outputs-tool-calling` returns the 404 page in this build.
- [ ] The build succeeds with zero lesson pages and the sitemap lists only `/` and `/about`.

## Scenario 2: The author previews an unfinished lesson

**Given:** a preview build (local dev or a Vercel preview deployment) where the catalog entry `structured-outputs-tool-calling` is `coming_soon` and only the contract fixture exists for it.
**When:** the author opens the home page and clicks the lesson.
**Then:** the lesson opens with a visible "Illustrative numbers" banner; the sidebar shows the entry with a "Preview" tag; the header shows a `PREVIEW` pill; search engines are told not to index the page.

### Acceptance Criteria
- [ ] The lesson is reachable from the home page and the sidebar in preview, and is not reachable in production.
- [ ] The placeholder banner is visible above the player and readable by screen readers.
- [ ] The page has `noindex` and `/robots.txt` disallows everything in preview.
- [ ] A fixture whose id is not in the catalog appears in a separate "Fixtures" track, preview only.
- [ ] `/dev/kitchen-sink` renders every entity kind, status, badge tone, link style and flow kind in preview, and does not exist in production.

## Scenario 3: A reader steps through a lesson with the keyboard

**Given:** the reader is on step 1 "Prompt & pray".
**When:** they press → four times, then ← once.
**Then:** the stepper, guide text, diagram and chips follow each step; they end on step 4 "Validate & retry"; the address bar shows `?step=validate-and-retry`; pressing the browser Back button returns to the page they came from, not to step 3.

### Acceptance Criteria
- [ ] → on the last step and ← on the first step do nothing.
- [ ] Home and End jump to the first and last step.
- [ ] Shortcuts do nothing while a modifier key is held or a dialog is open.
- [ ] Each step change is announced once: "Step 4 of 8: <title>".
- [ ] The stepper marks the current step with `aria-current="step"`.

## Scenario 4: A reader opens a shared deep link

**Given:** a link `/lessons/structured-outputs-tool-calling?step=tool-sprawl`.
**When:** the reader opens it.
**Then:** step 6 "Tool sprawl" is shown directly without animating through earlier steps, and the chips compare it with step 5 "Tool calling": Correct calls 78% ▼ −11 pp (regressed), Tokens / request 4,900 ▲ +3,450 (regressed), Cost / 1k $2.12 ▲ +$1.41 (regressed), Parse failures 0.0% = 0 (unchanged).

### Acceptance Criteria
- [ ] No transition plays on load; flows start shortly after the step appears.
- [ ] Deltas are always computed against the step immediately before, even if the reader never saw it.
- [ ] An unknown step id (`?step=nope`) opens step 1 without an error.
- [ ] The page's Open Graph image and title are the lesson's (the step parameter does not change them).

## Scenario 5: The diagram explains what changed between two steps

**Given:** the reader is on step 6 "Tool sprawl".
**When:** they move to step 7 "Shortlist".
**Then:** the existing components update their state (the LLM leaves the warning state, the tool leaves the error state), then the new "Tool shortlist" component fades in at its grid cell marked "NEW", then its connection to the App draws in, then the flows start: the question travels to the App, a lookup goes to the shortlist and returns "6 tools", the App calls the LLM, and so on, looping after a short pause.

### Acceptance Criteria
- [ ] Phases run in order: exits, updates and moves, enters, connections, flows (verified with a builder lesson where a component also exits and another moves).
- [ ] Connections attached to a moving component follow it during the move.
- [ ] Flows with the same order start together; the next order starts after the slowest one finishes.
- [ ] The "lookup" hop (measured 40 ms) runs at the minimum visual duration, and the Wire readout shows its label "similarity search".
- [ ] On step 1 the "JSONDecodeError" flow ends on json.loads with a red × marker.
- [ ] The recap step (no flows) shows the "Correctness layers" group box and nothing loops.

## Scenario 6: Metrics show what improved and what got worse

**Given:** the reader is on step 1.
**When:** they move to step 2 "JSON mode".
**Then:** Parse failures tween from 12.0% to 1.5% and show ▼ −10.5 pp in the improved colour; Correct calls show 68% ▲ +7 pp improved; Tokens / request show 640 tokens ▲ +30 regressed; LLM calls / request show 1.00 calls = 0 unchanged.

### Acceptance Criteria
- [ ] One chip per declared metric, in declared order (6 chips).
- [ ] Step 1 shows values with no deltas.
- [ ] A metric that is `null` shows `—` and no delta on that step and on the next one (builder lesson).
- [ ] Every chip's tooltip shows its description and the step's measurement ("variant json_mode, n = 200"); it opens on keyboard focus as well as hover.
- [ ] Improved and regressed are distinguishable without colour (▲/▼ glyph plus sign plus screen-reader text such as "down 10.5 percentage points, improved").
- [ ] Formatting matches the contract: 1180 ms → "1.2 s", 0.31 usd → "$0.31", 1450 → "1,450 tokens".
- [ ] Every value matches the contract's shared formatting vectors byte for byte. In the fixture that means step 2 latency 1150 ms shows "1.2 s" (delta "▼ −30 ms", improved, even though both steps read 1.2 s) and step 6 latency 2650 ms shows "2.7 s" (decimal-representation half-up rounding, `.planning/decisions.md`).

## Scenario 7: Step text, code and optional blocks

**Given:** the reader is on step 5 "Tool calling".
**When:** they read the guide panel.
**Then:** they see the chapter label TECHNIQUE, the title, two paragraphs with inline code and bold rendered, an insight callout, the "what changed" list with update/add markers, the highlighted Python snippet "A minimal tool-calling loop", the measurement line, and a "View trace" link to the Langfuse URL.

### Acceptance Criteria
- [ ] On step 6 the "In production" block appears; on steps without it, the block is absent (no empty heading).
- [ ] The "View trace" link appears only on steps whose `trace_url` is set (step 5 in the fixture) and opens in a new tab.
- [ ] Steps without `code` or `callout` show neither container.
- [ ] Inline Markdown renders `code`, bold, italics and https links; text such as `p95 < 2 s` and `a * b` appears literally; no HTML is ever injected.
- [ ] Goals tick off as the reader reaches their steps; clicking a goal jumps to its step.

## Scenario 8: A reader who prefers reduced motion

**Given:** the operating system requests reduced motion.
**When:** the reader steps through the lesson.
**Then:** each step's diagram appears instantly; no tokens move; each connection that carries a flow shows numbered order markers with direction arrows; the Sequence list under the diagram is expanded; metric values change without tweening.

### Acceptance Criteria
- [ ] No element animates position, opacity or scale (verified by the component test and an e2e run with `reducedMotion: "reduce"`).
- [ ] The Sequence list for step 1 reads, in order: User to App (request), App to LLM "reply only with JSON", LLM to App (response), App to json.loads "JSONDecodeError" (error).
- [ ] Theme switch and page transitions do not animate.

## Scenario 9: A reader pauses or replays the animation

**Given:** step 4 "Validate & retry" is looping its seven flows.
**When:** the reader presses Pause (or P), moves to step 5, then presses Replay (R).
**Then:** tokens freeze on Pause; step 5 appears in its final state with flows still paused; Replay re-runs the transition from step 4 to step 5 and the flows play once Pause is released.

### Acceptance Criteria
- [ ] Pause state persists across step changes and is reflected in the button's pressed state.
- [ ] Space pauses only when focus is on the stage or the page body; on a focused button it activates the button.
- [ ] Flows stop when the stage scrolls out of view or the tab is hidden, and resume when visible.

## Scenario 10: A mobile reader

**Given:** an iPhone-sized viewport (390 × 844).
**When:** the reader opens the lesson.
**Then:** the layout stacks: header with a menu button, metric chips in a horizontally scrollable row, the diagram scaled to fit (with an Expand button for a full-screen view), a compact stepper, the guide text, and a sticky bottom bar "Back · 3 / 8 · Next". Swiping left on the diagram goes to the next step.

### Acceptance Criteria
- [ ] The catalog opens as a modal drawer; Escape or the close button closes it and focus returns to the menu button.
- [ ] The bottom bar's buttons are at least 44 × 44 px.
- [ ] Diagram labels stay legible (diagram never scales below 0.6; beyond that it scrolls horizontally).
- [ ] No horizontal page scroll at 320 px width.

## Scenario 11: Theme

**Given:** a first-time visitor whose system is in dark mode.
**When:** they open any page, switch to light with the toggle, and reload.
**Then:** the first paint is dark, the toggle switches to light instantly, and after reload the light theme is applied before first paint (no flash).

### Acceptance Criteria
- [ ] Both themes pass axe colour-contrast checks on home, lesson, about and 404.
- [ ] The diagram, chips and code blocks switch theme without re-rendering or re-highlighting.

## Scenario 12: Sharing a lesson on LinkedIn

**Given:** a production deployment with lesson 1 `ready` and measured.
**When:** the author shares `/lessons/structured-outputs-tool-calling` on LinkedIn.
**Then:** the preview card shows the lesson OG image (dark, track "01 · FOUNDATIONS", title, two headline deltas such as "Correct calls 61% → 88%", a thumbnail of the recap diagram), the lesson title and its summary.

### Acceptance Criteria
- [ ] `og:image` is an absolute URL to a 1200 × 630 PNG generated at build, with `og:image:alt`.
- [ ] A placeholder lesson's OG image carries "ILLUSTRATIVE NUMBERS".
- [ ] The page has a canonical URL, meta description equal to the summary, and `LearningResource` JSON-LD.
- [ ] The lesson appears in the sitemap with `lastmod` equal to its run date.

## Scenario 13: Provenance is auditable

**Given:** a ready lesson with `lab_commit` `3f9c2ab` and dataset BFCL v3 (Apache-2.0).
**When:** the reader scrolls below the player.
**Then:** a Provenance card lists the models by role with their upstream ids (e.g. generator `deepseek-v4.1-flash`), the dataset with its licence, link, pinned revision and sample size, the run date, the lab commit linked to `github.com/fsrosa/applied-ai-step-by-step`, and notes; a Metric definitions list explains each metric and whether higher or lower is better.

### Acceptance Criteria
- [ ] The lab commit link is hidden for placeholder lessons and for all-zero commits.
- [ ] Dataset links open in a new tab and show the licence text.

## Scenario 14: Lesson navigation across the catalog

**Given:** a preview build where two lessons are routable: `structured-outputs-tool-calling` (track 01) and a builder fixture in the Fixtures track.
**When:** the reader finishes the last step of the first lesson.
**Then:** the primary button reads "Next lesson: <title>" and the pager below the player links to the next routable lesson; coming-soon lessons in between are skipped.

### Acceptance Criteria
- [ ] The first routable lesson has no "previous" card; the last has no "next" card.
- [ ] The crumb reads "01 · Foundations / Lesson 1 of 3" using catalog positions (including coming-soon entries).

## Scenario 14b: Footer, author and licence

**Given:** any page in a production build.
**When:** the reader scrolls to the footer or opens `/about`.
**Then:** they see the author's name with GitHub and LinkedIn links, "Code and content: MIT" linking to the repository's `LICENSE`, and a link to the source repository; no analytics or third-party script is loaded.

### Acceptance Criteria
- [ ] The built HTML contains no request to an analytics, tracking or third-party script domain, and the site sets no cookies.
- [ ] The about page names the stack and the method, including that samples are small and every metric shows its `n`.

## Scenario 15: No JavaScript

**Given:** JavaScript is disabled.
**When:** the reader opens a lesson.
**Then:** they see the lesson header, step 1 with its diagram (static SVG), and a full text transcript of every step; the home page and sidebar work fully.

### Acceptance Criteria
- [ ] The transcript contains every step title and body paragraph.

## Scenario 16: Quality gates before launch

**Given:** the site CI workflow on a pull request.
**When:** it runs.
**Then:** lint, typecheck, unit and component tests, production and preview builds, the bundle budget, Playwright (desktop Chromium, mobile Chromium, mobile WebKit, production smoke), axe checks and Lighthouse all pass.

### Acceptance Criteria
- [ ] Lighthouse ≥ 95 for performance, accessibility, best practices and SEO on `/` and the lesson page (mobile profile).
- [ ] Lesson page JS ≤ 110 KB gzip; home JS ≤ 3 KB gzip.
- [ ] Domain coverage ≥ 90% lines.
- [ ] A Vercel preview deployment of the PR serves preview content; merging to `main` deploys production content.
- [ ] A commit that only changes `lessons/` still triggers a Vercel deployment; a commit that only changes `lab/` does not.
- [ ] A production deployment built through the Vercel CLI (run from the repo root) contains every `ready` lesson from `lessons/`; a deployment that cannot read `../lessons` fails the build instead of publishing an empty catalog.
