import { entity, scene } from "./__fixtures__/builders";
import { gridGeometry } from "./geometry";
import { focusX, scrollLeftFor } from "./stage-focus";

const geo = gridGeometry({ cols: 6, rows: 3 });

describe("stage focus on narrow screens", () => {
  const s = scene({
    entities: [
      entity("client", "service", 0, 1),
      entity("gateway", "service", 3, 1, { status: "active" }),
      entity("backup", "service", 5, 2),
    ],
  });

  it("looks at what is new or highlighted in the step", () => {
    expect(focusX(s, new Set(), geo)).toBe(724);
    expect(focusX(s, new Set(["backup"]), geo)).toBe((724 + 1124) / 2);
  });

  it("looks at the whole scene when nothing stands out", () => {
    const calm = scene({ entities: [entity("a", "service", 0, 0), entity("b", "service", 2, 0)] });
    expect(focusX(calm, new Set(), geo)).toBe((124 + 524) / 2);
    expect(focusX(scene({ entities: [] }), new Set(), geo)).toBe(geo.width / 2);
  });

  it("muted components do not attract the view", () => {
    const muted = scene({
      entities: [entity("a", "service", 0, 0), entity("m", "service", 5, 0, { status: "muted" })],
    });
    expect(focusX(muted, new Set(), geo)).toBe((124 + 1124) / 2);
  });

  it("centres the focus and clamps to the scrollable range", () => {
    expect(scrollLeftFor(624, geo, 749, 390)).toBe(Math.round((624 / 1248) * 749 - 195));
    expect(scrollLeftFor(0, geo, 749, 390)).toBe(0);
    expect(scrollLeftFor(1248, geo, 749, 390)).toBe(359);
    expect(scrollLeftFor(624, geo, 300, 390)).toBe(0);
  });
});
