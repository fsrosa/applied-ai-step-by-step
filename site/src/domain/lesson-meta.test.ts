import { exampleLesson, movesAndExitsLesson } from "./__fixtures__/builders";
import { absoluteUrl, headlineDeltas, labCommitUrl, lessonSeo } from "./lesson-meta";

const repo = "https://github.com/fsrosa/applied-ai-step-by-step";

describe("headline deltas", () => {
  it("compares the first measured step with the last, first declared metrics first", () => {
    expect(headlineDeltas(exampleLesson).map((h) => `${h.label} ${h.from} → ${h.to}`)).toEqual([
      "Parse failures 12.0% → 0.0%",
      "Correct calls 61% → 88%",
    ]);
  });

  it("skips steps that were not measured", () => {
    const [first] = headlineDeltas(movesAndExitsLesson(), 1);
    expect(first?.from).toBe("70%");
    expect(first?.to).toBe("75%");
  });
});

describe("provenance links", () => {
  it("all-zero commits get no commit link", () => {
    expect(labCommitUrl(exampleLesson.provenance, repo)).toBeNull();
    expect(labCommitUrl({ ...exampleLesson.provenance, placeholder: false }, repo)).toBeNull();
  });

  it("placeholder lessons still link their lab commit", () => {
    const provenance = { ...movesAndExitsLesson().provenance, placeholder: true };
    expect(labCommitUrl(provenance, repo)).toBe(`${repo}/commit/3f9c2ab`);
  });

  it("a measured lesson links its lab commit", () => {
    expect(labCommitUrl(movesAndExitsLesson().provenance, repo)).toBe(`${repo}/commit/3f9c2ab`);
  });
});

describe("lesson SEO", () => {
  const seo = lessonSeo(
    exampleLesson,
    { trackNumber: "01", trackTitle: "Foundations", index: 1, of: 3 },
    "https://example.vercel.app",
  );

  it("titles, describes and canonicalises the lesson", () => {
    expect(seo.title).toBe("Structured outputs & tool calling · Applied AI, Step by Step");
    expect(seo.description).toBe(exampleLesson.summary);
    expect(seo.canonical).toBe("https://example.vercel.app/lessons/structured-outputs-tool-calling");
    expect(seo.ogImage).toBe("https://example.vercel.app/og/structured-outputs-tool-calling.png");
    expect(seo.ogImageAlt).toContain("01 · Foundations");
  });

  it("emits LearningResource JSON-LD", () => {
    expect(seo.jsonLd).toMatchObject({
      "@type": "LearningResource",
      educationalLevel: "intermediate",
      timeRequired: "PT12M",
      dateModified: "2026-11-30",
    });
  });

  it("builds absolute URLs with or without a trailing slash", () => {
    expect(absoluteUrl("https://a.b/", "x")).toBe("https://a.b/x");
    expect(absoluteUrl("https://a.b", "")).toBe("https://a.b/");
    expect(lessonSeo(exampleLesson, null, "https://a.b").ogImageAlt).not.toContain("·");
  });
});
