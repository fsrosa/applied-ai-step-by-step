/** Recap-scene thumbnail for OG images: cards and lines only, no text or icons. */
import type { Layout, Scene } from "@contract/lesson";
import { cellCenter, gridGeometry, linkSegment, nodeRect } from "./geometry";
import type { Palette } from "./tokens";

const round = (n: number) => Math.round(n * 10) / 10;

export function sceneThumbnailSvg(scene: Scene, layout: Layout, palette: Palette): string {
  const geo = gridGeometry(layout);
  const centres = new Map(scene.entities.map((e) => [e.id, cellCenter(geo, e.col, e.row)]));
  const status: Record<string, string> = {
    active: palette.accent,
    warning: palette.warning,
    error: palette.error,
  };
  const lines = scene.links.flatMap((l) => {
    const a = centres.get(l.source);
    const b = centres.get(l.target);
    if (!a || !b) return [];
    const s = linkSegment(geo, a, b);
    const dash = l.style === "dashed" || l.style === "broken" ? ` stroke-dasharray="8 6"` : "";
    const stroke = l.style === "broken" ? palette.error : palette["border-strong"];
    const opacity = l.style === "muted" ? ` stroke-opacity="0.4"` : "";
    return [
      `<line x1="${round(s.from.x)}" y1="${round(s.from.y)}" x2="${round(s.to.x)}" y2="${round(s.to.y)}" stroke="${stroke}" stroke-width="3"${dash}${opacity}/>`,
    ];
  });
  const cards = scene.entities.map((e) => {
    const r = nodeRect(geo, centres.get(e.id) ?? { x: 0, y: 0 });
    const stroke = status[e.status] ?? palette["border-strong"];
    const opacity = e.status === "muted" ? ` opacity="0.5"` : "";
    return `<rect x="${round(r.x)}" y="${round(r.y)}" width="${r.w}" height="${r.h}" rx="8" fill="${palette.surface}" stroke="${stroke}" stroke-width="2.5"${opacity}/>`;
  });
  const icons = scene.entities.map((e) => {
    const r = nodeRect(geo, centres.get(e.id) ?? { x: 0, y: 0 });
    return `<rect x="${round(r.x + 14)}" y="${round(r.y + 16)}" width="32" height="32" rx="5" fill="${palette["surface-sunken"]}"/><rect x="${round(r.x + 58)}" y="${round(r.y + 22)}" width="78" height="9" rx="4.5" fill="${palette["text-muted"]}" opacity="0.7"/><rect x="${round(r.x + 58)}" y="${round(r.y + 37)}" width="48" height="7" rx="3.5" fill="${palette["text-subtle"]}" opacity="0.5"/>`;
  });
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${geo.width} ${geo.height}" width="${geo.width}" height="${geo.height}">${lines.join("")}${cards.join("")}${icons.join("")}</svg>`;
}
