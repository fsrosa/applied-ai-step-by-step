import type { Catalog } from "@contract/catalog";
import { v1Catalog } from "./__fixtures__/builders";
import {
  type AvailableLesson,
  buildNavigation,
  contentModeFrom,
  firstRoutable,
  lessonPosition,
  prevNext,
} from "./catalog-nav";

const fixture = (title: string): AvailableLesson => ({ source: "fixture", title, summary: `${title} summary.` });
const file = (title: string): AvailableLesson => ({ source: "lessons", title, summary: `${title} summary.` });

const withReady = (ids: string[]): Catalog => ({
  ...v1Catalog,
  tracks: v1Catalog.tracks.map((t) => ({
    ...t,
    lessons: t.lessons.map((e) => (ids.includes(e.id) ? { ...e, status: "ready" as const } : e)),
  })),
});

describe("content mode", () => {
  it.each([
    [{ CONTENT_MODE: "preview", VERCEL_ENV: "production", isDev: false }, "preview"],
    [{ CONTENT_MODE: "production", isDev: true }, "production"],
    [{ isDev: true }, "preview"],
    [{ isDev: false }, "production"],
    [{ VERCEL_ENV: "production", isDev: false }, "production"],
    [{ VERCEL_ENV: "preview", isDev: false }, "preview"],
    [{ VERCEL_ENV: "development", isDev: false }, "preview"],
    [{ CONTENT_MODE: "nonsense", VERCEL_ENV: "", isDev: false }, "production"],
  ] as const)("%j → %s", (env, expected) => {
    expect(contentModeFrom(env)).toBe(expected);
  });
});

describe("catalog navigation", () => {
  it("lists all nine lessons under four numbered tracks in catalog order", () => {
    const nav = buildNavigation(v1Catalog, new Map(), "production");
    expect(nav.tracks.map((t) => `${t.number} ${t.title}`)).toEqual([
      "01 Foundations",
      "02 Retrieval",
      "03 Agents",
      "04 Production",
    ]);
    expect(nav.tracks.flatMap((t) => t.entries).length).toBe(9);
    expect(nav.tracks[0]?.entries[0]?.summary).toMatch(/^Move from prompt-only JSON/);
  });

  it("production shows coming-soon lessons but does not link them", () => {
    const nav = buildNavigation(
      v1Catalog,
      new Map([["structured-outputs-tool-calling", fixture("Structured")]]),
      "production",
    );
    const entry = nav.tracks[0]?.entries[0];
    expect(entry?.href).toBeNull();
    expect(entry?.tag).toBe("coming_soon");
  });

  it("with no ready lessons production has no lesson pages", () => {
    expect(buildNavigation(v1Catalog, new Map(), "production").routable).toEqual([]);
  });

  it("a ready lesson with a file is linked in production", () => {
    const nav = buildNavigation(
      withReady(["rag-hybrid-rerank"]),
      new Map([["rag-hybrid-rerank", file("RAG")]]),
      "production",
    );
    expect(nav.routable).toEqual(["rag-hybrid-rerank"]);
    expect(nav.tracks[1]?.entries[1]?.href).toBe("/lessons/rag-hybrid-rerank");
    expect(nav.tracks[1]?.entries[1]?.tag).toBeNull();
  });

  it("preview links a coming-soon lesson when its fixture exists", () => {
    const nav = buildNavigation(
      v1Catalog,
      new Map([["structured-outputs-tool-calling", fixture("Structured")]]),
      "preview",
    );
    expect(nav.routable).toEqual(["structured-outputs-tool-calling"]);
    expect(nav.tracks[0]?.entries[0]?.tag).toBe("preview");
  });

  it("fixtures outside the catalog get their own preview track", () => {
    const available = new Map([
      ["structured-outputs-tool-calling", fixture("Structured")],
      ["kitchen-sink", fixture("Kitchen sink")],
    ]);
    const preview = buildNavigation(v1Catalog, available, "preview");
    const last = preview.tracks[preview.tracks.length - 1];
    expect(last?.title).toBe("Fixtures");
    expect(last?.number).toBe("05");
    expect(last?.entries.map((e) => e.id)).toEqual(["kitchen-sink"]);
    expect(preview.routable).toEqual(["structured-outputs-tool-calling", "kitchen-sink"]);
    expect(buildNavigation(v1Catalog, available, "production").tracks.length).toBe(4);
  });

  it("prev/next skips lessons that are not routable", () => {
    const available = new Map([
      ["structured-outputs-tool-calling", fixture("Structured")],
      ["capstone-document-qa", fixture("Capstone")],
    ]);
    const nav = buildNavigation(v1Catalog, available, "preview");
    expect(prevNext(nav, "structured-outputs-tool-calling").prev).toBeNull();
    expect(prevNext(nav, "structured-outputs-tool-calling").next?.id).toBe("capstone-document-qa");
    expect(prevNext(nav, "capstone-document-qa").next).toBeNull();
    expect(prevNext(nav, "unknown")).toEqual({ prev: null, next: null });
    expect(firstRoutable(nav)?.id).toBe("structured-outputs-tool-calling");
    expect(firstRoutable(buildNavigation(v1Catalog, new Map(), "production"))).toBeNull();
  });

  it("the crumb counts catalog positions, coming-soon lessons included", () => {
    const nav = buildNavigation(v1Catalog, new Map(), "production");
    expect(lessonPosition(nav, "structured-outputs-tool-calling")).toEqual({
      trackNumber: "01",
      trackTitle: "Foundations",
      index: 1,
      of: 3,
    });
    expect(lessonPosition(nav, "observability-langfuse")?.index).toBe(3);
    expect(lessonPosition(nav, "missing")).toBeNull();
  });
});
