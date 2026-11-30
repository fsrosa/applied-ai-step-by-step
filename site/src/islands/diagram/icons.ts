/**
 * Monochrome entity icons on a 24-unit grid (design.md §4.2). Rendered with stroke only.
 * Most glyphs are Lucide (ISC licence, https://lucide.dev); `llm`, `vector_db`, `embedder`,
 * `reranker` and `mcp_server` are drawn for this site.
 */
import type { EntityKind } from "@contract/lesson";

export interface IconShape {
  /** SVG path data, stroked. */
  readonly d: string;
  /** Path data filled with the stroke colour (small solid details). */
  readonly fill?: string;
}

const circle = (cx: number, cy: number, r: number) =>
  `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
const rect = (x: number, y: number, w: number, h: number, r: number) =>
  `M${x + r} ${y}h${w - 2 * r}a${r} ${r} 0 0 1 ${r} ${r}v${h - 2 * r}a${r} ${r} 0 0 1 ${-r} ${r}h${-(w - 2 * r)}a${r} ${r} 0 0 1 ${-r} ${-r}v${-(h - 2 * r)}a${r} ${r} 0 0 1 ${r} ${-r}z`;

export const ICONS: Readonly<Record<EntityKind, IconShape>> = {
  client: {
    d: "M18 5a2 2 0 0 1 2 2v8.526a2 2 0 0 0 .212.897l1.068 2.127a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45l1.068-2.127A2 2 0 0 0 4 15.526V7a2 2 0 0 1 2-2zM20.054 15.987H3.946",
  },
  human: { d: `${circle(12, 8, 5)}M20 21a8 8 0 0 0-16 0` },
  service: { d: `${rect(2, 2, 20, 8, 2)}${rect(2, 14, 20, 8, 2)}M6 6h.01M6 18h.01` },
  llm: {
    d: "M12 2.5l8.2 4.75v9.5L12 21.5l-8.2-4.75v-9.5z",
    fill: "M12 7.6l1.25 3.15 3.15 1.25-3.15 1.25L12 16.4l-1.25-3.15L7.6 12l3.15-1.25z",
  },
  agent: { d: `M12 8V4H8${rect(4, 8, 16, 12, 2)}M2 14h2M20 14h2M15 13v2M9 13v2` },
  tool: {
    d: "M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z",
  },
  mcp_server: { d: "M9 2v5M15 2v5M5 7h14v3a7 7 0 0 1-14 0zM12 17v5M9.5 12.5v-3l2.5 2 2.5-2v3" },
  gateway: {
    d: `${rect(2, 14, 20, 8, 2)}M6.01 18H6M10.01 18H10M15 10v4M17.84 7.17a4 4 0 0 0-5.66 0M20.66 4.34a8 8 0 0 0-11.31 0`,
  },
  cache: {
    d: "M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z",
  },
  guardrail: {
    d: "M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1zM9 12l2 2 4-4",
  },
  validator: {
    d: "M3.85 8.62a4 4 0 0 1 4.78-4.77 4 4 0 0 1 6.74 0 4 4 0 0 1 4.78 4.78 4 4 0 0 1 0 6.74 4 4 0 0 1-4.77 4.78 4 4 0 0 1-6.75 0 4 4 0 0 1-4.78-4.77 4 4 0 0 1 0-6.76zM9 12l2 2 4-4",
  },
  retriever: { d: `${circle(11, 11, 8)}M21 21l-4.34-4.34` },
  search_index: {
    d: `M14 2v4a2 2 0 0 0 2 2h4M4.268 21a2 2 0 0 0 1.727 1H18a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v3M9 18l-1.5-1.5${circle(5, 14, 3)}`,
  },
  vector_db: {
    d: "M4 5.5a8 2.5 0 1 0 16 0a8 2.5 0 1 0-16 0M4 5.5v13a8 2.5 0 0 0 16 0v-13",
    fill: `${circle(8.5, 11.5, 1.25)}${circle(14.5, 13, 1.25)}${circle(10.5, 16.5, 1.25)}`,
  },
  database: { d: "M3 5a9 3 0 1 0 18 0a9 3 0 1 0-18 0M3 5v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0" },
  embedder: { d: "M3 8h6M3 12h4M3 16h6M10.5 12h4.5M13 9.5l2.5 2.5-2.5 2.5M18.5 6.5H17v11h1.5M20.5 6.5H22v11h-1.5" },
  reranker: { d: "M3 6h4M3 12h8M3 18h12M19 18V6M16.5 8.5 19 6l2.5 2.5" },
  processor: {
    d: `${rect(4, 4, 16, 16, 2)}${rect(9, 9, 6, 6, 1)}M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2`,
  },
  ocr: {
    d: "M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2M7 8h8M7 12h10M7 16h6",
  },
  document: {
    d: "M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7zM14 2v4a2 2 0 0 0 2 2h4M10 9H8M16 13H8M16 17H8",
  },
  dataset: { d: `M12 3v18${rect(3, 3, 18, 18, 2)}M3 9h18M3 15h18` },
  evaluator: {
    d: "M16 16l3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1zM2 16l3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1zM7 21h10M12 3v18M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2",
  },
  observability: {
    d: "M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2",
  },
  checkpointer: { d: "M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8M3 3v5h5M12 7v5l4 2" },
  queue: { d: `${rect(3, 3, 18, 18, 2)}M21 9H3M21 15H3` },
  generic: { d: rect(3, 3, 18, 18, 2) },
};
