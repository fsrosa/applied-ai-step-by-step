/** Content modes and catalog navigation (contract §5.6, site spec §3.1). */
import type { Catalog, LessonStatus } from "@contract/catalog";

export type ContentMode = "production" | "preview";

export function contentModeFrom(env: {
  CONTENT_MODE?: string | undefined;
  VERCEL_ENV?: string | undefined;
  isDev: boolean;
}): ContentMode {
  if (env.CONTENT_MODE === "production" || env.CONTENT_MODE === "preview") return env.CONTENT_MODE;
  if (env.isDev) return "preview";
  if (env.VERCEL_ENV === undefined || env.VERCEL_ENV === "" || env.VERCEL_ENV === "production") return "production";
  return "preview";
}

export interface AvailableLesson {
  readonly source: "lessons" | "fixture";
  readonly title: string;
  readonly summary: string;
}

export interface NavEntry {
  readonly id: string;
  readonly title: string;
  readonly summary: string | null;
  readonly status: LessonStatus;
  readonly href: string | null;
  readonly tag: "coming_soon" | "preview" | null;
}

export interface NavTrack {
  readonly number: string;
  readonly id: string;
  readonly title: string;
  readonly summary: string | null;
  readonly entries: readonly NavEntry[];
}

export interface Navigation {
  readonly tracks: readonly NavTrack[];
  readonly routable: readonly string[];
}

export const FIXTURES_TRACK_ID = "fixtures";

export function lessonHref(id: string): string {
  return `/lessons/${id}`;
}

export function buildNavigation(
  catalog: Catalog,
  available: ReadonlyMap<string, AvailableLesson>,
  mode: ContentMode,
): Navigation {
  const catalogIds = new Set<string>();
  const tracks: NavTrack[] = catalog.tracks.map((track, i) => ({
    number: String(i + 1).padStart(2, "0"),
    id: track.id,
    title: track.title,
    summary: track.summary,
    entries: track.lessons.map((entry): NavEntry => {
      catalogIds.add(entry.id);
      const file = available.get(entry.id);
      const readyWithFile = entry.status === "ready" && file?.source === "lessons";
      const previewable = mode === "preview" && !readyWithFile && file !== undefined;
      const href = readyWithFile || previewable ? lessonHref(entry.id) : null;
      return {
        id: entry.id,
        title: entry.title,
        summary: entry.summary,
        status: entry.status,
        href,
        tag: previewable ? "preview" : href === null ? "coming_soon" : null,
      };
    }),
  }));

  if (mode === "preview") {
    const extras = [...available.entries()].filter(([id]) => !catalogIds.has(id));
    if (extras.length > 0) {
      tracks.push({
        number: String(tracks.length + 1).padStart(2, "0"),
        id: FIXTURES_TRACK_ID,
        title: "Fixtures",
        summary: "Preview-only lessons used to exercise the player.",
        entries: extras.map(([id, lesson]) => ({
          id,
          title: lesson.title,
          summary: lesson.summary,
          status: "coming_soon",
          href: lessonHref(id),
          tag: "preview",
        })),
      });
    }
  }

  const routable = tracks.flatMap((t) => t.entries.filter((e) => e.href !== null).map((e) => e.id));
  return { tracks, routable };
}

function findEntry(nav: Navigation, id: string): NavEntry | null {
  for (const t of nav.tracks) for (const e of t.entries) if (e.id === id) return e;
  return null;
}

export function prevNext(nav: Navigation, id: string): { prev: NavEntry | null; next: NavEntry | null } {
  const i = nav.routable.indexOf(id);
  if (i === -1) return { prev: null, next: null };
  const at = (k: number) => {
    const target = nav.routable[k];
    return target === undefined ? null : findEntry(nav, target);
  };
  return { prev: at(i - 1), next: at(i + 1) };
}

export interface LessonPosition {
  readonly trackNumber: string;
  readonly trackTitle: string;
  readonly index: number;
  readonly of: number;
}

export function lessonPosition(nav: Navigation, id: string): LessonPosition | null {
  for (const t of nav.tracks) {
    const i = t.entries.findIndex((e) => e.id === id);
    if (i !== -1) return { trackNumber: t.number, trackTitle: t.title, index: i + 1, of: t.entries.length };
  }
  return null;
}

/** First routable lesson, for the home page call to action. */
export function firstRoutable(nav: Navigation): NavEntry | null {
  const id = nav.routable[0];
  return id === undefined ? null : findEntry(nav, id);
}
