# Launch: checklist and LinkedIn outline

Going live is a human decision (constitution §6). This list is the gate.

## 1. Launch checklist

### Content
- [ ] Launch gate (`.planning/decisions.md`): **all 9 lessons** are `ready` in `lessons/catalog.json`, with `provenance.placeholder: false`, real `run_date`, `lab_commit`, models, datasets (with pinned revision) and real measured numbers. Production deploys before this point are fine (they show only ready lessons); the announcement waits.
- [ ] `make contract-check` green on `main`.
- [ ] Every ready lesson re-read in production mode: numbers match the lab run, "In production" blocks contain no client names, data or confidential numbers (charter).
- [ ] Home intro, `/about` (author, method, stack, colophon) and footer copy reviewed; English only; no self-promotion.
- [ ] Dataset licences shown and linked on each lesson.

### Quality
- [ ] Site CI green: lint, typecheck, unit/component tests, both builds, bundle budget, Playwright (3 device projects + production smoke), axe, Lighthouse ≥ 95 on every category.
- [ ] Manual pass: keyboard-only, VoiceOver/Safari, NVDA/Firefox, reduced motion, both themes, 320 px width, slow 4G throttling.
- [ ] Real devices: one iPhone (Safari), one Android (Chrome), one desktop Firefox.

### Deployment
- [ ] Vercel project: root `site`, include files outside root, Node 22.x, production branch `main`, GitHub repo connected; any CLI deploy runs from the repo root (`spec.md` §3.6).
- [ ] Production URL is the `*.vercel.app` domain (no custom domain); `PUBLIC_SITE_URL` set to it or left unset (falls back to `VERCEL_PROJECT_PRODUCTION_URL`).
- [ ] Root `LICENSE` (MIT) present; footer and `/about` link to it; no analytics or third-party scripts in the built HTML.
- [ ] Production build checked: no `/dev/` pages, no Fixtures track, no `PREVIEW` pill, `robots.txt` allows, sitemap lists home, about and ready lessons.
- [ ] Preview deployments are `noindex`.

### SEO and sharing
- [ ] OG image per ready lesson and default OG verified with the LinkedIn Post Inspector (`linkedin.com/post-inspector`) and an X/Slack unfurl.
- [ ] Sitemap submitted to Google Search Console (optional).
- [ ] Canonical and OG URLs use the production `*.vercel.app` domain.

### After launch
- [ ] Spot-check Core Web Vitals in PageSpeed Insights after a week (no analytics or Speed Insights on the site).
- [ ] Lesson updates (re-runs): new JSON + catalog in one PR; Vercel deploys automatically.

## 2. LinkedIn post outline (English, draft)

Tone: direct, technical, no self-promotion; must stand on its own without the link (charter).

1. **Hook (1–2 lines):** a measured number, not a claim. For example: "Asking a model to 'reply only with JSON' failed 12% of the time on a public function-calling benchmark. Four changes later: 0% parse failures, 88% correct calls, at about twice the latency." (Use the real numbers from the measured lesson.)
2. **What it is (2 lines):** "Applied AI, Step by Step": interactive walkthroughs of AI engineering patterns I have built in production. Each one is an animated diagram you step through; the metrics at every step come from real runs on public datasets.
3. **What you will see, starting with lesson 1 (3–5 bullets):** prompt-only JSON vs JSON mode vs strict schema; validation with one retry; native tool calling; why 48 tools make the model worse and costlier; a tool shortlist that recovers accuracy.
4. **One trade-off made explicit (1–2 lines):** e.g. "Native tool calling bought +X pp correct calls for ~2× latency. The diagram shows where the second model call comes from."
5. **How the numbers are made (1–2 lines):** offline runs through a LiteLLM gateway, traced in Langfuse, exported as JSON; the site only replays them. Every lesson lists its models, dataset, licence and run date.
6. **The rest of the set (1 line):** the other 8 lessons, all live (RAG hybrid + rerank, OCR ingestion, evals in CI, LangGraph with human-in-the-loop, multi-agent + MCP, gateway fallbacks, …).
7. **Call to action (1 line):** link to the lesson (not the home page) so the OG card shows the lesson image; ask a concrete question ("How do you keep tool selection accurate as your toolset grows?").
8. **Hashtags (≤ 3):** e.g. #AIEngineering #LLM #RAG.

Attach nothing else: the OG card is the visual. Post a short screen recording (10–15 s, stepping through 3 steps) as a follow-up comment or a second post.
