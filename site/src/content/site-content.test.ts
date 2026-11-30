import formatVectors from "../../../contract/fixtures/format-vectors.json";
import markdownVectors from "../../../contract/fixtures/markdown-vectors.json";
import { exampleLesson, movesAndExitsLesson, v1Catalog } from "../domain/__fixtures__/builders";
import { gatewayFallbackFixture } from "../dev/fixtures/gateway-fallback";
import { kitchenSink } from "../dev/kitchen-sink";
import {
  buildSiteContent,
  ContentError,
  isLessonFixturePath,
  lessonPageModel,
  loadSources,
  type RawSources,
} from "./site-content";

const LESSONS = "../../../lessons";
const FIXTURES = "../../../contract/fixtures";

const raw = (overrides: Partial<RawSources> = {}): RawSources => ({
  lessonFiles: { [`${LESSONS}/catalog.json`]: v1Catalog },
  fixtureFiles: {
    [`${FIXTURES}/structured-outputs-tool-calling.example.json`]: exampleLesson,
    [`${FIXTURES}/format-vectors.json`]: formatVectors,
    [`${FIXTURES}/markdown-vectors.json`]: markdownVectors,
  },
  siteFixtures: [gatewayFallbackFixture],
  ...overrides,
});

describe("content sources", () => {
  it("only *.example.json fixtures are lessons; test vectors are never loaded", () => {
    expect(isLessonFixturePath(`${FIXTURES}/structured-outputs-tool-calling.example.json`)).toBe(true);
    expect(isLessonFixturePath(`${FIXTURES}/format-vectors.json`)).toBe(false);
    expect(isLessonFixturePath(`${FIXTURES}/markdown-vectors.json`)).toBe(false);
    const loaded = loadSources(raw());
    expect([...loaded.fixtures.keys()]).toEqual(["structured-outputs-tool-calling", "fixture-gateway-fallback"]);
  });

  it("a missing catalog fails the build instead of publishing an empty site", () => {
    expect(() => loadSources(raw({ lessonFiles: {} }))).toThrow(ContentError);
  });

  it("an unknown schema version fails the build", () => {
    const bad = { ...exampleLesson, schema_version: 2 };
    expect(() =>
      loadSources(raw({ lessonFiles: { [`${LESSONS}/catalog.json`]: v1Catalog, [`${LESSONS}/x.json`]: bad } })),
    ).toThrow(/schema_version/);
    expect(() => loadSources(raw({ lessonFiles: { [`${LESSONS}/catalog.json`]: null } }))).toThrow(ContentError);
  });

  it("accepts modules with a default export", () => {
    const loaded = loadSources(raw({ lessonFiles: { [`${LESSONS}/catalog.json`]: { default: v1Catalog } } }));
    expect(loaded.catalog.tracks).toHaveLength(4);
  });
});

describe("site content", () => {
  it("production with zero ready lessons has no lesson pages and is indexable", () => {
    const content = buildSiteContent(loadSources(raw()), "production", undefined);
    expect(content.nav.routable).toEqual([]);
    expect(content.noindex).toBe(false);
    expect(content.lessonsById.size).toBe(0);
  });

  it("preview routes the example fixture and the site fixtures, noindex unless overridden", () => {
    const content = buildSiteContent(loadSources(raw()), "preview", undefined);
    expect(content.nav.routable).toEqual(["structured-outputs-tool-calling", "fixture-gateway-fallback"]);
    expect(content.noindex).toBe(true);
    expect(buildSiteContent(loadSources(raw()), "preview", "false").noindex).toBe(false);
  });

  it("a lesson file wins over a fixture with the same id", () => {
    const file = { ...movesAndExitsLesson(), id: "structured-outputs-tool-calling", title: "From the lab" };
    const content = buildSiteContent(
      loadSources(
        raw({
          lessonFiles: {
            [`${LESSONS}/catalog.json`]: v1Catalog,
            [`${LESSONS}/structured-outputs-tool-calling.json`]: file,
          },
        }),
      ),
      "preview",
      undefined,
    );
    expect(content.lessonsById.get("structured-outputs-tool-calling")?.source).toBe("lessons");
    expect(content.lessonsById.get("structured-outputs-tool-calling")?.lesson.title).toBe("From the lab");
  });

  it("builds the lesson page model with crumb position and pager", () => {
    const content = buildSiteContent(loadSources(raw()), "preview", undefined);
    const page = lessonPageModel(content, "structured-outputs-tool-calling");
    expect(page.position).toEqual({ trackNumber: "01", trackTitle: "Foundations", index: 1, of: 3 });
    expect(page.prev).toBeNull();
    expect(page.next?.id).toBe("fixture-gateway-fallback");
    expect(() => lessonPageModel(content, "rag-hybrid-rerank")).toThrow(ContentError);
  });

  it("the kitchen sink covers every entity kind once", () => {
    const kinds = new Set(kitchenSink.steps[0]?.scene.entities.map((e) => e.kind));
    expect(kinds.size).toBe(26);
  });
});
