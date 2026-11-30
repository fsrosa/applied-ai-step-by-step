# Research: Reference interaction model (designed-to-scale)

Source: `https://designed-to-scale.vercel.app/assets/index-BjdPFbgR.js` (Vite SPA, ~790 KB minified, inspected with `rg` / `node`). We copy the **interaction model only**; palette, isometric look and component styling are explicitly out of scope (see `AGENTS.md`).

## 1. How content is modelled

All 40 lessons are plain JS object literals compiled into the bundle. Authoring uses small helper constructors (`block(x, y, {...})`, `db(x, y)`, `link(from, to, pts, {...})`) to avoid repetition, but the resulting data is plain data.

### Catalog
```js
[{ id: "scaling", num: "02", title: "Scaling", color: "green",
   lessons: [{ id: "vertical-horizontal", title: "Vertical vs Horizontal", ready: true }, ...] }, ...]
```
- Tracks ("modules") are an ordered array; lessons within a track are ordered.
- `ready: true` marks finished lessons; everything else renders as unfinished / coming soon. Only 2 of ~40 entries are `ready` — the catalog is deliberately ahead of the content.
- Prev/next navigation is derived by flattening tracks in order.

### Lesson
```js
{ id, title, summary, minutes, level /* beginner|intermediate|advanced */,
  metrics: ["dns", "connect", "total"],      // ids into a GLOBAL metric registry
  legend: ["req", "res", ["ping", "handshake"]], // which packet kinds to explain
  goals: [{ text, step /* index */ }],
  steps: [...] }
```

### Step
```js
{ short: "Find address",              // stepper label
  chapter: "technique",               // setup|problem|solution|technique|tradeoff|insight|recap
  title, body: ["<p>-level HTML strings with <code>, <b>, <span class=term>"],
  callout: { kind: "tip"|"insight"|"warn"|"next", text },
  changes: ["+ DNS resolver", "~ DNS answer cached", "− Server B down"],  // prefix = op
  metrics: { dns: 20, connect: null, total: 20 },  // every lesson metric, null = not yet
  scene: { entities: { id: {...} }, links: { id: {...} }, flows: [...] } }
```

### Scene
- **Entities** (dict keyed by id): `{ type: block|db|device|queue|crowd|zone|panel|ghost|ring, x, y, color, glyph, label: string|string[], sub, tags: [{text, tone, icon}], cpu, heat, dead }`. Positions are **explicit grid coordinates authored by hand**; there is no auto-layout. `tags` are small badges with a tone (`green|red|amber|violet|gray`). `cpu/heat/dead` are visual state knobs.
- **Links** (dict keyed by id): `{ from, to, pts /* waypoints */, heads: end|both, label, labelTone, style: dashed|off|cut|beat }`. `off` = muted/inactive, `cut` = broken.
- **Flows** (array): animated packets. `{ route: [linkIds], kind: req|res|slow|heavy|write|msg|poison|ping|fail…, bounce: true /* go back along route */, rate /* packets/s */, speed, hold /* dwell at end */, fail /* probability */ }` or `{ fanout: true, routes: [{ path, weight }] }` for weighted or parallel paths.
- **Panels** (`type: panel`) are in-scene text cards ("Where the time went"), docked by the player.

### Metrics
Global registry: `{ dns: { label, icon, fmt, level? } }`. `fmt` formats (ms/s, %, req/s); `level(value) → good|warn|bad|none` uses absolute thresholds. Values may also be categorical strings in some lessons (`"yes"/"no"`, `"eventually"`).

## 2. How the player steps

- URL hash `#/<lesson>/<step>` (1-based) drives state; deep links are first-class.
- **Every step carries a full scene snapshot**, not a diff. On `goTo(step)` the renderer diffs by id against what is on screen:
  1. **exit** entities absent from the new snapshot (420 ms),
  2. **move/update** entities whose props changed (820 ms),
  3. **enter** new entities, staggered (680 ms, 130 ms stagger),
  4. **draw** links (560 ms),
  5. start flows.
- Flows loop continuously while the step is visible (rate-driven spawning). A packet walks its route segment by segment, optionally bounces back (response), and ends with an "ok" or "fail" burst.
- **Metric chips**: one per lesson metric, in declared order. On step change, numeric values **tween from the previous value** (900 ms ease-out) and the chip pulses when changed; `data-level` applies good/warn/bad colouring from the metric's thresholds. `null` renders as `—`.
- `changes` render as a short "what changed" list with +/~/− markers (also indexed for search).
- `goals` link to step indices (a "you will learn" list that jumps into the lesson).

## 3. What we adopt, adapt, or drop

| Reference | Our contract | Why |
|---|---|---|
| Full scene snapshot per step, diff by id | **Adopt** | Simplest to author and to replay; deep links render without replaying history. |
| Dicts keyed by id | **Adapt → arrays with `id`** | JSON parsers silently drop duplicate keys; arrays let the validator catch duplicates. |
| Free-form `x, y` + link waypoints | **Adapt → integer grid `col,row`, straight links** | Hand-authorable by the lab; no auto-layout and no waypoint routing. |
| Visual knobs `cpu/heat/dead/color/glyph` | **Adapt → `kind` + `status` + `badges`** | Semantic state; the site owns visuals and icons per kind. |
| Packet routes over link ids, `bounce`, `rate` | **Adapt → `path` over entity ids, explicit `kind: request|response|error|event`, `order` for sequencing** | Our scenes tell causal stories (call → tool → result) better told as ordered hops than as continuous traffic. |
| Global metric registry with JS formatters | **Adapt → per-lesson metric definitions** (`format`, `unit`, `precision`, `better`) | Data-only and auditable; lessons are independent. |
| Absolute `level` thresholds | **Adapt → delta colouring from `better`** | Our metrics vary by dataset and model; "improved or regressed vs previous step" is the honest signal. |
| Categorical metric values | **Drop** | All our metrics are measured numbers. |
| HTML in body text | **Drop → restricted inline Markdown** | No HTML injection surface; renderer-agnostic. |
| `changes` as prefixed strings | **Adapt → `{op, text}`** | Typed, no string parsing. |
| Chapters (7 kinds) | **Adapt → 4** (`problem|technique|tradeoff|recap`) | Charter decision. |
| `ready` flag | **Adapt → `status: ready|coming_soon`** | Charter decision; enum leaves room to grow. |
| Panels, legend, zone/ring/crowd types, link waypoints | **Drop for v1** | Not needed by the 9 lessons; `groups` cover the zone use case. |
