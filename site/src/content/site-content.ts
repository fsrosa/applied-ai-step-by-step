/**
 * Build-time orchestration: turns raw lesson/catalog/fixture documents into the site's content
 * model for a content mode. Pure apart from the inputs it is given (sources.ts does the I/O).
 */
import type { Catalog } from "@contract/catalog";
import type { Lesson } from "@contract/lesson";
import {
  type AvailableLesson,
  buildNavigation,
  type ContentMode,
  lessonPosition,
  type LessonPosition,
  type Navigation,
  type NavEntry,
  prevNext,
} from "../domain/catalog-nav";

export interface RawSources {
  /** `lessons/*.json` keyed by path, catalog included. */
  readonly lessonFiles: Readonly<Record<string, unknown>>;
  /** `contract/fixtures/*.example.json` keyed by path. */
  readonly fixtureFiles: Readonly<Record<string, unknown>>;
  /** Typed preview fixtures authored in `site/src/dev/fixtures`. */
  readonly siteFixtures: readonly Lesson[];
}

export interface LoadedSources {
  readonly catalog: Catalog;
  readonly lessons: ReadonlyMap<string, Lesson>;
  readonly fixtures: ReadonlyMap<string, Lesson>;
}

export class ContentError extends Error {}

const CATALOG_FILE = "catalog.json";
const basename = (path: string) => path.slice(path.lastIndexOf("/") + 1);

/** Only `*.example.json` files in `contract/fixtures/` are lessons; the rest are test vectors. */
export function isLessonFixturePath(path: string): boolean {
  return basename(path).endsWith(".example.json");
}

function versioned(path: string, doc: unknown): unknown {
  const data = (doc as { default?: unknown })?.default ?? doc;
  if (typeof data !== "object" || data === null || (data as { schema_version?: unknown }).schema_version !== 1) {
    throw new ContentError(`${path}: unsupported or missing schema_version (expected 1)`);
  }
  return data;
}

export function loadSources(raw: RawSources): LoadedSources {
  const catalogPath = Object.keys(raw.lessonFiles).find((p) => basename(p) === CATALOG_FILE);
  if (!catalogPath) {
    throw new ContentError("lessons/catalog.json is missing: refusing to build an empty catalog");
  }
  const catalog = versioned(catalogPath, raw.lessonFiles[catalogPath]) as Catalog;
  const lessons = new Map<string, Lesson>();
  for (const [path, doc] of Object.entries(raw.lessonFiles)) {
    if (path === catalogPath) continue;
    const lesson = versioned(path, doc) as Lesson;
    lessons.set(lesson.id, lesson);
  }
  const fixtures = new Map<string, Lesson>();
  for (const [path, doc] of Object.entries(raw.fixtureFiles)) {
    if (!isLessonFixturePath(path)) continue;
    const lesson = versioned(path, doc) as Lesson;
    fixtures.set(lesson.id, lesson);
  }
  for (const lesson of raw.siteFixtures) fixtures.set(lesson.id, lesson);
  return { catalog, lessons, fixtures };
}

export interface ResolvedLesson {
  readonly lesson: Lesson;
  readonly source: "lessons" | "fixture";
}

export interface SiteContent {
  readonly mode: ContentMode;
  readonly noindex: boolean;
  readonly catalog: Catalog;
  readonly nav: Navigation;
  readonly lessonsById: ReadonlyMap<string, ResolvedLesson>;
}

/** Lesson files win over fixtures with the same id; fixtures only exist in preview. */
export function buildSiteContent(
  sources: LoadedSources,
  mode: ContentMode,
  noindexOverride: string | undefined,
): SiteContent {
  const lessonsById = new Map<string, ResolvedLesson>();
  if (mode === "preview") {
    for (const [id, lesson] of sources.fixtures) lessonsById.set(id, { lesson, source: "fixture" });
  }
  for (const [id, lesson] of sources.lessons) lessonsById.set(id, { lesson, source: "lessons" });
  const available = new Map<string, AvailableLesson>(
    [...lessonsById].map(([id, r]) => [id, { source: r.source, title: r.lesson.title, summary: r.lesson.summary }]),
  );
  const nav = buildNavigation(sources.catalog, available, mode);
  return {
    mode,
    noindex: mode === "preview" && noindexOverride !== "false",
    catalog: sources.catalog,
    nav,
    lessonsById,
  };
}

export interface LessonPageModel {
  readonly lesson: Lesson;
  readonly source: "lessons" | "fixture";
  readonly position: LessonPosition | null;
  readonly prev: NavEntry | null;
  readonly next: NavEntry | null;
}

export function lessonPageModel(content: SiteContent, id: string): LessonPageModel {
  const resolved = content.lessonsById.get(id);
  if (!resolved || !content.nav.routable.includes(id)) throw new ContentError(`lesson ${id} is not routable`);
  const { prev, next } = prevNext(content.nav, id);
  return { ...resolved, position: lessonPosition(content.nav, id), prev, next };
}
