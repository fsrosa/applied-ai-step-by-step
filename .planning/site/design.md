# Design System: "Trace"

Status: proposal (part of `.planning/site/`, spec state `draft`). Distinct by construction from the reference (no beige `#f4ebe0`, no dark outlines, no pastel fills, no isometric blocks).

## 1. Concept and mood

**Trace** treats every lesson as an instrument reading: a schematic on a calm dot grid, signals (flows) pulsing along wires, metrics shown like oscilloscope readouts. The name echoes both a signal trace and a Langfuse trace, which is exactly what each step is: one measured variant.

Mood words: **precise, technical, calm.** Think a lab notebook crossed with a well-made developer tool.

Principles:
1. **Monochrome structure, colour means something.** Neutrals carry layout; colour appears only for state (active, warning, error), flow kind, and metric delta classification.
2. **Never colour alone.** Every colour signal has a second channel: glyph (▲ ▼ ×), shape (token shape), line style (dashed), or text.
3. **Numbers are first-class.** Monospaced, tabular figures; units always visible; deltas signed.
4. **Quiet motion that explains causality.** Movement only shows what changed and what travels where; nothing decorative loops except the flows the reader is asked to watch, and those can be paused.

## 2. Palette

Cool graphite neutrals with a slight blue cast, one interaction accent ("Signal" cobalt), and semantic colours. All values below are the source of truth for `site/src/styles/tokens.css` (CSS custom properties, one block per theme on `:root[data-theme]`).

### 2.1 Light ("Bench")

| Token | Hex | Use |
|---|---|---|
| `--bg` | `#F5F7FA` | Page background |
| `--surface` | `#FFFFFF` | Cards, nodes, chips |
| `--surface-sunken` | `#EDF1F5` | Stage background, code blocks |
| `--grid-dot` | `#BFC8D3` | Stage dot grid (decorative) |
| `--border` | `#D5DCE4` | Card/divider hairlines (decorative) |
| `--border-strong` | `#7F8B9A` | Control boundaries, links in diagram (3.46:1 on surface) |
| `--text` | `#0E1620` | Primary text |
| `--text-muted` | `#46525F` | Secondary text |
| `--text-subtle` | `#5F6B7A` | Captions, sublabels |
| `--accent` | `#1F5BD6` | "Signal": focus ring, active path, request tokens, primary button bg (white text 5.96:1) |
| `--accent-text` | `#1A4FBC` | Accent used as text / links |
| `--accent-tint` | `#E9F0FD` | Current step, selected backgrounds |
| `--response` | `#0A7468` | Response tokens |
| `--improved` / tint | `#137A3A` / `#E9F5EE` | Metric improved |
| `--regressed` / tint | `#B4231B` / `#FCEDEB` | Metric regressed |
| `--warning` / tint | `#A35A00` / `#FBF1E3` | Entity `warning`, callout `warning`, badge `warning` |
| `--error` | `#C0271D` | Entity `error`, `error` tokens, `broken` links |

### 2.2 Dark ("Night shift")

| Token | Hex | Use |
|---|---|---|
| `--bg` | `#0A0D11` | |
| `--surface` | `#11151B` | |
| `--surface-sunken` | `#0D1116` | |
| `--grid-dot` | `#2A3440` | |
| `--border` | `#232B35` | |
| `--border-strong` | `#5B6878` | (3.22:1 on surface) |
| `--text` | `#E6EBF1` | |
| `--text-muted` | `#A6B1BF` | |
| `--text-subtle` | `#8693A3` | |
| `--accent` | `#6B9DFF` | Primary button uses `--bg` text on accent (7.32:1) |
| `--accent-text` | `#8AB2FF` | |
| `--accent-tint` | `#121E33` | |
| `--response` | `#3CC4B2` | |
| `--improved` / tint | `#4CC383` / `#0F2219` | |
| `--regressed` / tint | `#FF7B70` / `#2A1513` | |
| `--warning` / tint | `#F2B142` / `#2A1F0C` | |
| `--error` | `#FF6D61` | |

### 2.3 Contrast check (WCAG 2.2, computed with the relative-luminance formula)

| Pair | Light | Dark | Requirement |
|---|---|---|---|
| text on surface / bg | 18.19 / 16.95 | 15.27 / 16.24 | 4.5 |
| text-muted on surface / sunken | 7.98 / 7.03 | 8.42 / 8.71 | 4.5 |
| text-subtle on surface / sunken | 5.43 / 4.78 | 5.86 / 6.06 | 4.5 |
| accent-text on surface | 7.27 | 8.63 | 4.5 |
| accent on surface (focus ring, tokens) | 5.96 | 6.88 | 3.0 |
| primary button label on accent | 5.96 (white) | 7.32 (`--bg`) | 4.5 |
| response on sunken | 4.99 | 8.78 | 3.0 (graphic), 4.5 if text |
| improved text on improved tint | 4.84 | 7.47 | 4.5 |
| regressed text on regressed tint | 5.77 | 6.85 | 4.5 |
| warning text on warning tint | 4.68 | 8.57 | 4.5 |
| error on surface | 5.92 | 6.64 | 4.5 |
| border-strong (links, control borders) on surface | 3.46 | 3.22 | 3.0 (non-text) |
| text on accent tint | 15.89 | — | 4.5 |

`--border` and `--grid-dot` are decorative only (never the sole boundary of an interactive control). The contrast table is enforced by a unit test over `tokens.ts` (see spec §4) so palette edits cannot silently regress.

Theme selection: follows `prefers-color-scheme` by default; the toggle stores an explicit choice in `localStorage` key `aai:theme` (`light | dark`), applied pre-paint by a 6-line inline script.

## 3. Typography

Self-hosted via Fontsource (OFL), Latin subset, `font-display: swap`, the body face preloaded.

| Role | Face | Notes |
|---|---|---|
| UI and prose | **IBM Plex Sans Variable** (`@fontsource-variable/ibm-plex-sans`) | Engineered, neutral, highly legible; weights 400/500/600. |
| Numbers, code, ids, diagram sublabels, eyebrow labels | **IBM Plex Mono** 400/500 (`@fontsource/ibm-plex-mono`) | Same design family, tabular by nature; reads as "instrument". |
| OG images only | IBM Plex Sans 400/600 static WOFF (`@fontsource/ibm-plex-sans`) | satori cannot use variable/WOFF2. |

Scale (rem at 16 px): 0.75 (eyebrow, mono uppercase, +0.06em tracking) · 0.8125 (captions) · 0.9375 (UI) · 1 (body) · 1.125 (step title mobile) · 1.375 (step title) · 1.75 (lesson title) · 2.5 (home hero). Body line-height 1.6, headings 1.2, measure ≤ 68ch in the guide. Metrics use `font-variant-numeric: tabular-nums`. Fallback stack: `"IBM Plex Sans Variable", system-ui, -apple-system, "Segoe UI", sans-serif` with `size-adjust` metric overrides to limit CLS.

## 4. Diagram language

Stage = sunken surface with a dot at each grid-cell corner (`--grid-dot`, r = 1). ViewBox units: cell 200 × 120, padding 24.

### 4.1 Entity node

- Card 168 × 64, radius 6, `--surface` fill, 1 px `--border-strong` stroke.
- Left: 32 × 32 icon tile (`--surface-sunken`, radius 4) with a 20-unit monochrome icon (`--text-muted`).
- Right: label (Plex Sans 500, 14) and optional sublabel (Plex Mono 400, 11, `--text-subtle`). Labels that do not fit are truncated with an ellipsis by the `fitLabel` deriver; the full text is in a `<title>`.
- Badges: up to 3 pills under the card (Plex Mono 10, height 18), tone → `neutral` (border only), `info` (accent tint/text), `good` (improved tint/text), `warning`, `bad` (regressed tint/text).

Status (always two channels):

| Status | Treatment |
|---|---|
| `idle` | Default. |
| `active` | 1.5 px `--accent` stroke + soft 4-unit accent halo (static, no pulse). |
| `warning` | `--warning` stroke + small ▲ glyph at top-right corner. |
| `error` | `--error` stroke + × glyph at top-right corner. |
| `muted` | 45% opacity, dashed stroke. |
| derived **new** (entered this step) | Mono "NEW" micro-tag above the card in accent, until the next step. |

### 4.2 Iconography

One icon per `EntityKind`, monochrome, 24-unit grid, 1.5 stroke, round caps, drawn as inline `<path>` data in `site/src/islands/diagram/icons.ts` (no runtime icon dependency). Base set copied from **Lucide** (ISC licence, attribution in the colophon); five custom glyphs where Lucide has no precise metaphor.

| Kind | Icon | Kind | Icon |
|---|---|---|---|
| client | lucide `laptop` | search_index | lucide `file-search` |
| human | lucide `user-round` | vector_db | **custom**: cylinder with three scattered points |
| service | lucide `server` | database | lucide `database` |
| llm | **custom**: hexagon with an inner spark (model core) | embedder | **custom**: text line → vector arrow `[ ]` |
| agent | lucide `bot` | reranker | **custom**: three bars re-sorted by length with arrow |
| tool | lucide `wrench` | processor | lucide `cpu` |
| mcp_server | **custom**: plug with "M" socket | ocr | lucide `scan-text` |
| gateway | lucide `router` | document | lucide `file-text` |
| cache | lucide `zap` | dataset | lucide `table` |
| guardrail | lucide `shield-check` | evaluator | lucide `scale` |
| validator | lucide `badge-check` | observability | lucide `activity` |
| retriever | lucide `search` | checkpointer | lucide `history` |
| queue | lucide `rows-3` | generic | lucide `square` |

(Lucide names verified at implementation; the dev kitchen-sink page renders all 26 for review.)

### 4.3 Links

Straight segments clipped to node edges, `--border-strong`, 1.25 units. Arrowheads: small open chevrons (one marker per style; no `context-stroke`). Labels: Plex Mono 11 on a `--surface-sunken` pill at the midpoint.

| Style | Treatment |
|---|---|
| `solid` | Solid line. |
| `dashed` | 5 / 4 dash. |
| `muted` | 35% opacity. |
| `broken` | `--error` dashed line with a × mark at the midpoint (label sits above the mark). |

### 4.4 Groups

Rounded rectangle (radius 10) around member cells, inset 8 units, 1 px dashed `--border-strong`, fill `--accent` at 4% opacity. Label as a mono uppercase tab on the top-left edge.

### 4.5 Flow tokens

Shape-coded so kinds are distinguishable without colour:

| Kind | Token | End marker |
|---|---|---|
| `request` | filled circle r 5, `--accent`, 18-unit fading tail | small ring expand at target |
| `response` | filled diamond 10, `--response`, tail | small ring expand |
| `event` | hollow circle r 5, `--text-subtle`, dashed tail | none (fire-and-forget fades) |
| `error` | filled circle r 5, `--error` | × burst on the last entity, card flashes `--error` stroke once |

Concurrent tokens on the same link in opposite directions are offset ±4 units perpendicular to the line. The flow `label` rides above the token; the `payload` appears in the stage's **Wire** readout (Plex Mono, single line, ellipsised) and in the **Sequence** list.

## 5. Metric chips

```
┌──────────────────────────┐
│ CORRECT CALLS        (i) │  eyebrow: mono 11 uppercase, --text-muted
│ 68%                      │  value: mono 500, 22, tabular
│ ▲ +7 pp   improved       │  delta row: mono 12, colour + glyph + sr text
└──────────────────────────┘
```

- Surface card, 1 px `--border`, radius 6. Classification tints the delta row only (`--improved`/`--regressed` text on its tint); `unchanged` shows `= 0` in `--text-subtle`; no delta row content (`—`) on the first step or when either value is null.
- Glyph shows the **direction of the value** (▲ up, ▼ down); colour shows **good or bad** (from `better`). So "Parse failures ▼ −10.5 pp" is green.
- Delta formatting: same formatter as the value, signed (`+`, `−` U+2212), percent deltas in **pp** (percentage points), integer/decimal without unit, durations switch ms/s like values.
- On change: the value tweens (600 ms, ease-out) and the card border flashes `--accent` once (200 ms). Reduced motion: values swap instantly, no flash.
- `(i)` opens a tooltip (focusable button, also on hover) with `description`, `better` direction and the step's `measurement` (`variant`, `n = 200`).
- Desktop: chip row across the top of the stage; mobile: horizontally scrollable row with scroll-snap.

## 6. Motion language

Calm, causal, quick. One easing family: `--ease-standard: cubic-bezier(0.2, 0, 0, 1)` (decelerate), tokens use `cubic-bezier(0.4, 0, 0.2, 1)`.

| Phase | Duration | Notes |
|---|---|---|
| Exit (entities, their links, groups) | 200 ms | fade + 2-unit drop |
| Update / move | 360 ms | position tween; status/text cross-fade |
| Enter | 280 ms, 50 ms stagger (capped at 300 ms total stagger) | fade + scale 0.96 → 1 |
| Link enter / update | 280 ms | stroke draw from source to target |
| Flow hop | 700 ms per hop; with `duration_ms`: `clamp(700 × √(duration_ms / 500), 350, 2200)` per hop of that flow | visual speed only; the measured value is shown in the Wire readout |
| Arrival marker | 240 ms | ring / × burst |
| Gap between order groups | 80 ms | |
| Loop pause after last group | 1200 ms | |
| Metric tween | 600 ms | |

Empty phases collapse to 0. Deep link / first render: no transition, flows start after 400 ms. `prefers-reduced-motion: reduce`: snapshots swap instantly, tokens do not move; instead each link that carries a flow shows numbered order markers (①②…) with direction arrows, and the Sequence list is expanded. Pause (button, `P`, `Space` on stage) freezes the clock; the stage also pauses when off-screen or the tab is hidden.

Page transitions: CSS cross-document View Transitions (`@view-transition { navigation: auto; }`), 150 ms fade, disabled under reduced motion. No JS router.

## 7. Layout and components

- Desktop ≥ 1200 px: sidebar 264 px · main (lesson header, stage card, stepper) · rail 384 px (guide, goals).
- Tablet 960–1199: sidebar becomes a `<dialog>` drawer; main + rail.
- Stack < 960: drawer; header; chips (scroll row); stage (min scale 0.6, horizontal scroll beyond that, "Expand" opens a full-screen dialog in landscape-friendly layout); stepper (compact ruler, labels hidden); guide; sticky bottom bar `Back · 3 / 8 · Next` (44 px targets).
- **Stepper as a ruler**: a horizontal track with one tick per step, chapter segments labelled in mono uppercase above (`PROBLEM · TECHNIQUE · TRADEOFF · RECAP`), current step = accent tick + label, past steps solid ticks, future steps hollow. Each tick is a button labelled with `short` (and full title in its accessible name).
- **Callouts**: left 3 px rule + mono eyebrow (`INSIGHT`, `TIP`, `WARNING`); insight = accent, tip = response teal, warning = warning amber. No filled pastel boxes.
- **In production** block: distinct "field notes" treatment, `--surface-sunken`, eyebrow `IN PRODUCTION`, author initials marker.
- **Placeholder banner**: full-width strip above the player, warning tint, text "Illustrative numbers: this lesson has not been measured yet." with ▲ glyph; `role="note"`.
- **Preview pill** in the header on preview builds: mono `PREVIEW`.
- Focus: 2 px `--accent` outline, 2 px offset, on every interactive element.

## 8. Logo and wordmark

**Mark, "the step trace":** a single polyline that rises in three equal steps (like a step function on a scope), with a small node at each corner and a filled accent node at the end. Reads as "step by step", as a signal trace, and as a tiny pipeline diagram. Drawn on a 32-unit grid, 2-unit stroke `currentColor`, final node `--accent`. Works at 16 px (favicon keeps the polyline + final node only).

```
            ●   ← accent node
        ┌───┘
    ┌───┘
 ───┘
```

**Wordmark:** `Applied AI` in Plex Sans 600 + `, step by step` in Plex Mono 400 `--text-muted`, one line on desktop; stacked on mobile (`Applied AI` / `step by step`). The comma is kept so the name reads as written in the charter.

Assets: `site/public/favicon.svg` (theme-aware via `prefers-color-scheme` inside the SVG), `apple-touch-icon.png` (180, generated at build from the same SVG via resvg), OG template uses mark + wordmark.

## 9. OG image template (1200 × 630)

Dark theme always (stands out in a light LinkedIn feed). Left: mark + wordmark (small), track eyebrow (`01 · FOUNDATIONS`), lesson title (Plex Sans 600, 56), summary (2 lines max). Right/bottom: headline deltas from the first measured step to the last (first two declared metrics with non-null values, e.g. `Correct calls 61% → 88%`, `Parse failures 12.0% → 0.0%`) and a thumbnail of the recap scene (nodes as cards, links as lines, no icons) rendered by a pure SVG string deriver. Placeholder lessons get an `ILLUSTRATIVE NUMBERS` tag so a preview OG can never be mistaken for measured data.
