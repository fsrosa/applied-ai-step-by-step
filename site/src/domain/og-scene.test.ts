import { exampleLesson, fallbackLesson, link, scene } from "./__fixtures__/builders";
import { sceneThumbnailSvg } from "./og-scene";
import { PALETTES } from "./tokens";

describe("OG scene thumbnail", () => {
  const recap = exampleLesson.steps[7]?.scene ?? scene();
  const svg = sceneThumbnailSvg(recap, exampleLesson.layout, PALETTES.dark);

  it("is a well-formed SVG sized to the lesson grid", () => {
    expect(svg.startsWith('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1048 408"')).toBe(true);
    expect(svg.endsWith("</svg>")).toBe(true);
  });

  it("draws one card per entity and one line per link", () => {
    expect(svg.match(/<rect [^>]*stroke-width="2.5"/g)).toHaveLength(recap.entities.length);
    expect(svg.match(/<line /g)).toHaveLength(recap.links.length);
  });

  it("marks broken and dashed links and status colours", () => {
    const fb = fallbackLesson().steps[1]?.scene ?? scene();
    const out = sceneThumbnailSvg(fb, { cols: 5, rows: 3 }, PALETTES.dark);
    expect(out).toContain(`stroke="${PALETTES.dark.error}" stroke-width="3" stroke-dasharray`);
    expect(out).toContain(`stroke="${PALETTES.dark.accent}"`);
  });

  it("skips links to missing entities", () => {
    expect(sceneThumbnailSvg(scene({ links: [link("a", "b")] }), { cols: 1, rows: 1 }, PALETTES.light)).not.toContain(
      "<line",
    );
  });
});
