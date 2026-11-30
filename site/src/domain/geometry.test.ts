import { entity, exampleLesson, link, scene } from "./__fixtures__/builders";
import {
  angleOf,
  BADGE_CLEARANCE,
  cellCenter,
  gridGeometry,
  groupRect,
  layoutWarnings,
  linkSegment,
  nodeRect,
  perpendicularOffset,
  pointAlong,
  segmentIntersectsRect,
  trimForBadges,
} from "./geometry";
import { estimateTextWidth, fitLabel } from "./label-fit";

const geo = gridGeometry({ cols: 5, rows: 3 });

describe("grid geometry", () => {
  it("sizes the viewBox from the lesson grid", () => {
    expect([geo.width, geo.height]).toEqual([1048, 408]);
    expect(gridGeometry({ cols: 12, rows: 8 }).width).toBe(2448);
  });

  it("centres each component in its cell", () => {
    expect(cellCenter(geo, 0, 0)).toEqual({ x: 124, y: 84 });
    expect(nodeRect(geo, { x: 124, y: 84 })).toEqual({ x: 40, y: 52, w: 168, h: 64 });
  });

  it("a horizontal connection stops just outside both cards", () => {
    const seg = linkSegment(geo, cellCenter(geo, 0, 1), cellCenter(geo, 2, 1));
    expect(seg.from.x).toBeCloseTo(124 + 84 + 4);
    expect(seg.to.x).toBeCloseTo(524 - 84 - 4);
    expect(angleOf(seg)).toBe(0);
  });

  it("a vertical connection is clipped on the card's top and bottom", () => {
    const seg = linkSegment(geo, cellCenter(geo, 2, 1), cellCenter(geo, 2, 0));
    expect(seg.from.y).toBeCloseTo(204 - 32 - 4);
    expect(seg.to.y).toBeCloseTo(84 + 32 + 4);
  });

  it("overlapping cards collapse the connection to a point", () => {
    const seg = linkSegment(geo, { x: 100, y: 100 }, { x: 110, y: 100 });
    expect(seg.from).toEqual(seg.to);
    expect(linkSegment(geo, { x: 1, y: 1 }, { x: 1, y: 1 }).from).toEqual({ x: 1, y: 1 });
  });

  it("samples points and perpendicular offsets along a connection", () => {
    const seg = { from: { x: 0, y: 0 }, to: { x: 10, y: 0 } };
    expect(pointAlong(seg, 0.5)).toEqual({ x: 5, y: 0 });
    expect(perpendicularOffset(seg, 4)).toEqual({ x: -0, y: 4 });
    expect(perpendicularOffset({ from: seg.from, to: seg.from }, 4)).toEqual({ x: 0, y: 0 });
  });

  it("a group box surrounds its member cells with an inset", () => {
    expect(
      groupRect(geo, [
        { col: 2, row: 0 },
        { col: 4, row: 0 },
      ]),
    ).toEqual({ x: 432, y: 32, w: 584, h: 104 });
    expect(groupRect(geo, [])).toEqual({ x: 0, y: 0, w: 0, h: 0 });
  });

  it("a connection into the bottom of a badged card stops below its badges", () => {
    const up = linkSegment(geo, cellCenter(geo, 2, 1), cellCenter(geo, 2, 0));
    const trimmed = trimForBadges(geo, up, false, true);
    expect(trimmed.from).toEqual(up.from);
    expect(trimmed.to.y).toBeCloseTo(up.to.y + BADGE_CLEARANCE);
    const down = linkSegment(geo, cellCenter(geo, 2, 0), cellCenter(geo, 2, 1));
    expect(trimForBadges(geo, down, true, false).from.y).toBeCloseTo(down.from.y + BADGE_CLEARANCE);
  });

  it("badges never trim connections that leave through a side or the top", () => {
    const side = linkSegment(geo, cellCenter(geo, 0, 1), cellCenter(geo, 2, 1));
    expect(trimForBadges(geo, side, true, true)).toEqual(side);
    const up = linkSegment(geo, cellCenter(geo, 2, 1), cellCenter(geo, 2, 0));
    expect(trimForBadges(geo, up, true, false)).toEqual(up);
  });

  it("keeps a short connection whole rather than trimming it away", () => {
    const seg = { from: { x: 0, y: 0 }, to: { x: 0, y: 20 } };
    expect(trimForBadges(geo, seg, true, false)).toEqual(seg);
    expect(trimForBadges(geo, { from: seg.from, to: seg.from }, true, true)).toEqual({ from: seg.from, to: seg.from });
  });

  it("detects a segment through a rectangle but not one that misses it", () => {
    const r = { x: 10, y: 10, w: 10, h: 10 };
    expect(segmentIntersectsRect({ from: { x: 0, y: 15 }, to: { x: 30, y: 15 } }, r)).toBe(true);
    expect(segmentIntersectsRect({ from: { x: 0, y: 0 }, to: { x: 30, y: 0 } }, r)).toBe(false);
    expect(segmentIntersectsRect({ from: { x: 0, y: 30 }, to: { x: 5, y: 30 } }, r)).toBe(false);
    expect(segmentIntersectsRect({ from: { x: 15, y: 0 }, to: { x: 15, y: 5 } }, r)).toBe(false);
  });
});

describe("layout warnings", () => {
  it("the example lesson draws no connection through another component", () => {
    for (const s of exampleLesson.steps) {
      expect(layoutWarnings(s.scene, geo).filter((w) => w.code === "link_crosses_entity")).toEqual([]);
    }
  });

  it("warns when a connection is drawn through a third component", () => {
    const s = scene({
      entities: [entity("a", "client", 0, 1), entity("b", "service", 2, 1), entity("c", "llm", 4, 1)],
      links: [link("a", "c")],
    });
    expect(layoutWarnings(s, geo)).toEqual([
      expect.objectContaining({ code: "link_crosses_entity", linkId: "a-c", entityId: "b" }),
    ]);
  });

  it("warns when a connection label sits on top of a component", () => {
    const s = scene({
      entities: [entity("a", "client", 0, 0), entity("b", "service", 2, 2), entity("c", "llm", 1, 1)],
      links: [link("a", "b", { label: "a very long label for this link" })],
    });
    expect(layoutWarnings(s, geo).map((w) => w.code)).toContain("label_overlaps_entity");
  });

  it("ignores links whose endpoints are missing", () => {
    expect(layoutWarnings(scene({ links: [link("x", "y")] }), geo)).toEqual([]);
  });
});

describe("label fitting", () => {
  it("keeps labels that fit", () => {
    expect(fitLabel("App", 100, 14, "sans")).toEqual({ text: "App", truncated: false });
  });

  it("truncates long labels with an ellipsis", () => {
    const fitted = fitLabel("A very long component label here", 100, 14, "sans");
    expect(fitted.truncated).toBe(true);
    expect(fitted.text.endsWith("\u2026")).toBe(true);
    expect(estimateTextWidth(fitted.text, 14, "sans")).toBeLessThanOrEqual(100);
  });

  it("monospace is 0.6 em per glyph", () => {
    expect(estimateTextWidth("abcd", 10, "mono")).toBe(24);
    expect(fitLabel("abcdefghij", 30, 10, "mono").text).toBe("abcd\u2026");
  });

  it("character classes change the sans width estimate", () => {
    expect(estimateTextWidth("iii", 10, "sans")).toBeLessThan(estimateTextWidth("MMM", 10, "sans"));
    expect(estimateTextWidth("A1 _x", 10, "sans")).toBeGreaterThan(0);
  });
});
