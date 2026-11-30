/** Grid geometry for the diagram stage (viewBox units, design.md §4). */
import type { Layout, Scene } from "@contract/lesson";
import { estimateTextWidth } from "./label-fit";

export interface Point {
  readonly x: number;
  readonly y: number;
}

export interface Rect {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
}

export interface Segment {
  readonly from: Point;
  readonly to: Point;
}

export interface GridGeometry {
  readonly cols: number;
  readonly rows: number;
  readonly cellW: number;
  readonly cellH: number;
  readonly pad: number;
  readonly nodeW: number;
  readonly nodeH: number;
  readonly width: number;
  readonly height: number;
}

/** Gap between a link end and the node edge, so arrowheads stay visible. */
export const LINK_GAP = 4;
export const GROUP_INSET = 8;
export const LINK_LABEL_FONT = 11;
export const LINK_LABEL_HEIGHT = 18;

export function gridGeometry(layout: Layout): GridGeometry {
  const cellW = 200;
  const cellH = 120;
  const pad = 24;
  return {
    cols: layout.cols,
    rows: layout.rows,
    cellW,
    cellH,
    pad,
    nodeW: 168,
    nodeH: 64,
    width: layout.cols * cellW + 2 * pad,
    height: layout.rows * cellH + 2 * pad,
  };
}

export function cellCenter(geo: GridGeometry, col: number, row: number): Point {
  return { x: geo.pad + col * geo.cellW + geo.cellW / 2, y: geo.pad + row * geo.cellH + geo.cellH / 2 };
}

export function nodeRect(geo: GridGeometry, center: Point): Rect {
  return { x: center.x - geo.nodeW / 2, y: center.y - geo.nodeH / 2, w: geo.nodeW, h: geo.nodeH };
}

/** Fraction of the vector `d` from the rect centre at which a ray leaves the rect expanded by `gap`. */
function exitFraction(geo: GridGeometry, dx: number, dy: number, gap: number): number {
  const hw = geo.nodeW / 2 + gap;
  const hh = geo.nodeH / 2 + gap;
  const tx = dx === 0 ? Infinity : hw / Math.abs(dx);
  const ty = dy === 0 ? Infinity : hh / Math.abs(dy);
  return Math.min(tx, ty);
}

/** Straight segment between two node centres, clipped to both node rectangles. */
export function linkSegment(geo: GridGeometry, a: Point, b: Point): Segment {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  if (dx === 0 && dy === 0) return { from: a, to: b };
  const t = exitFraction(geo, dx, dy, LINK_GAP);
  if (t >= 0.5) {
    const mid = { x: a.x + dx / 2, y: a.y + dy / 2 };
    return { from: mid, to: mid };
  }
  return { from: { x: a.x + dx * t, y: a.y + dy * t }, to: { x: b.x - dx * t, y: b.y - dy * t } };
}

/** Depth of the badge row under a card (gap + pill height), measured from the link's start gap. */
export const BADGE_CLEARANCE = 22;
const MIN_VISIBLE_LINK = 12;

/**
 * Shortens a link where it leaves or enters a card through the bottom edge and that card carries
 * badges, so the badge row never hides the arrowhead or the label.
 */
export function trimForBadges(geo: GridGeometry, seg: Segment, fromHasBadges: boolean, toHasBadges: boolean): Segment {
  const dx = seg.to.x - seg.from.x;
  const dy = seg.to.y - seg.from.y;
  const len = Math.hypot(dx, dy);
  if (len === 0) return seg;
  const throughHorizontalEdge = Math.abs(dy) * geo.nodeW > Math.abs(dx) * geo.nodeH;
  if (!throughHorizontalEdge) return seg;
  const along = BADGE_CLEARANCE / (Math.abs(dy) / len);
  let start = 0;
  let end = len;
  if (fromHasBadges && dy > 0) start = along;
  if (toHasBadges && dy < 0) end = len - along;
  if (end - start < MIN_VISIBLE_LINK) return seg;
  return {
    from: { x: seg.from.x + (dx / len) * start, y: seg.from.y + (dy / len) * start },
    to: { x: seg.from.x + (dx / len) * end, y: seg.from.y + (dy / len) * end },
  };
}

export function segmentLength(seg: Segment): number {
  return Math.hypot(seg.to.x - seg.from.x, seg.to.y - seg.from.y);
}

export function pointAlong(seg: Segment, fraction: number): Point {
  return {
    x: seg.from.x + (seg.to.x - seg.from.x) * fraction,
    y: seg.from.y + (seg.to.y - seg.from.y) * fraction,
  };
}

/** Offset vector of `units` perpendicular to the segment (left of its direction). */
export function perpendicularOffset(seg: Segment, units: number): Point {
  const len = segmentLength(seg);
  if (len === 0) return { x: 0, y: 0 };
  return { x: (-(seg.to.y - seg.from.y) / len) * units, y: ((seg.to.x - seg.from.x) / len) * units };
}

export function angleOf(seg: Segment): number {
  return (Math.atan2(seg.to.y - seg.from.y, seg.to.x - seg.from.x) * 180) / Math.PI;
}

export function groupRect(geo: GridGeometry, cells: readonly { col: number; row: number }[]): Rect {
  if (cells.length === 0) return { x: 0, y: 0, w: 0, h: 0 };
  const cols = cells.map((c) => c.col);
  const rows = cells.map((c) => c.row);
  const minCol = Math.min(...cols);
  const maxCol = Math.max(...cols);
  const minRow = Math.min(...rows);
  const maxRow = Math.max(...rows);
  return {
    x: geo.pad + minCol * geo.cellW + GROUP_INSET,
    y: geo.pad + minRow * geo.cellH + GROUP_INSET,
    w: (maxCol - minCol + 1) * geo.cellW - 2 * GROUP_INSET,
    h: (maxRow - minRow + 1) * geo.cellH - 2 * GROUP_INSET,
  };
}

/** Liang–Barsky: does the segment pass through the rect's interior? */
export function segmentIntersectsRect(seg: Segment, r: Rect): boolean {
  const dx = seg.to.x - seg.from.x;
  const dy = seg.to.y - seg.from.y;
  let t0 = 0;
  let t1 = 1;
  const checks: [number, number][] = [
    [-dx, seg.from.x - r.x],
    [dx, r.x + r.w - seg.from.x],
    [-dy, seg.from.y - r.y],
    [dy, r.y + r.h - seg.from.y],
  ];
  for (const [p, q] of checks) {
    if (p === 0) {
      if (q <= 0) return false;
    } else {
      const t = q / p;
      if (p < 0) t0 = Math.max(t0, t);
      else t1 = Math.min(t1, t);
      if (t0 >= t1) return false;
    }
  }
  return t1 - t0 > 1e-9;
}

export function rectsOverlap(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

export function linkLabelRect(seg: Segment, label: string): Rect {
  const mid = pointAlong(seg, 0.5);
  const w = estimateTextWidth(label, LINK_LABEL_FONT, "mono") + 12;
  return { x: mid.x - w / 2, y: mid.y - LINK_LABEL_HEIGHT / 2, w, h: LINK_LABEL_HEIGHT };
}

export interface LayoutWarning {
  readonly code: "link_crosses_entity" | "label_overlaps_entity";
  readonly linkId: string;
  readonly entityId: string;
  readonly message: string;
}

/** Authoring warnings for preview builds: links through third entities, labels over nodes. */
export function layoutWarnings(scene: Scene, geo: GridGeometry): LayoutWarning[] {
  const centres = new Map(scene.entities.map((e) => [e.id, cellCenter(geo, e.col, e.row)]));
  const warnings: LayoutWarning[] = [];
  for (const l of scene.links) {
    const a = centres.get(l.source);
    const b = centres.get(l.target);
    if (!a || !b) continue;
    const seg = linkSegment(geo, a, b);
    for (const e of scene.entities) {
      if (e.id === l.source || e.id === l.target) continue;
      const rect = nodeRect(geo, centres.get(e.id) as Point);
      if (segmentIntersectsRect(seg, rect)) {
        warnings.push({
          code: "link_crosses_entity",
          linkId: l.id,
          entityId: e.id,
          message: `Link ${l.id} is drawn through ${e.id}.`,
        });
      }
      if (l.label && rectsOverlap(linkLabelRect(seg, l.label), rect)) {
        warnings.push({
          code: "label_overlaps_entity",
          linkId: l.id,
          entityId: e.id,
          message: `Label of ${l.id} overlaps ${e.id}.`,
        });
      }
    }
  }
  return warnings;
}
