/**
 * Where a horizontally scrolled stage should look (narrow screens, min scale 0.6): the centre of
 * the components that are new this step or carry a status; the whole scene when none do.
 */
import type { Scene } from "@contract/lesson";
import { cellCenter, type GridGeometry } from "./geometry";

export function focusX(scene: Scene, newIds: ReadonlySet<string>, geo: GridGeometry): number {
  const salient = scene.entities.filter((e) => newIds.has(e.id) || (e.status !== "idle" && e.status !== "muted"));
  const pool = salient.length > 0 ? salient : scene.entities;
  if (pool.length === 0) return geo.width / 2;
  const xs = pool.map((e) => cellCenter(geo, e.col, e.row).x);
  return (Math.min(...xs) + Math.max(...xs)) / 2;
}

/** Scroll offset (px) that centres `x` (viewBox units) in a viewport, clamped to the content. */
export function scrollLeftFor(x: number, geo: GridGeometry, contentPx: number, viewportPx: number): number {
  if (contentPx <= viewportPx) return 0;
  const px = (x / geo.width) * contentPx;
  return Math.round(Math.min(contentPx - viewportPx, Math.max(0, px - viewportPx / 2)));
}
