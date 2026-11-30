import { heroLayout, heroScene } from "../content/hero-scene";
import type { SiteContent } from "../content/site-content";
import { lessonPosition } from "../domain/catalog-nav";
import { headlineDeltas } from "../domain/lesson-meta";
import { SITE } from "../site.config";
import type { OgCard } from "./render";

export function lessonOgCard(content: SiteContent, id: string): OgCard {
  const resolved = content.lessonsById.get(id);
  if (!resolved) throw new Error(`no lesson ${id}`);
  const { lesson } = resolved;
  const position = lessonPosition(content.nav, id);
  const recap = lesson.steps[lesson.steps.length - 1]!;
  return {
    eyebrow: position ? `${position.trackNumber} · ${position.trackTitle}` : null,
    title: lesson.title,
    summary: lesson.summary,
    deltas: headlineDeltas(lesson),
    scene: recap.scene,
    layout: lesson.layout,
    placeholder: lesson.provenance.placeholder,
  };
}

export function defaultOgCard(): OgCard {
  return {
    eyebrow: "Interactive lessons",
    title: "Applied AI engineering, measured step by step",
    summary: SITE.tagline,
    deltas: [],
    scene: heroScene,
    layout: heroLayout,
    placeholder: false,
  };
}
