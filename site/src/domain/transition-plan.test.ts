import { entity, exampleLesson, group, link, movesAndExitsLesson, scene } from "./__fixtures__/builders";
import { cellCenter, gridGeometry } from "./geometry";
import { diffScenes } from "./scene-diff";
import { TIMING } from "./timing";
import { finalCentres, planTransition, sampleTransition } from "./transition-plan";

const geo = gridGeometry({ cols: 5, rows: 3 });
const l = movesAndExitsLesson();
const s0 = l.steps[0]?.scene ?? scene();
const s1 = l.steps[1]?.scene ?? scene();

describe("transition plan", () => {
  const plan = planTransition(diffScenes(s0, s1), geo, TIMING, { instant: false });

  it("phases run in order: exits, updates and moves, enters, connections, flows", () => {
    const { exit, update, enter, link: links } = plan.phases;
    expect(exit).toEqual({ start: 0, duration: TIMING.EXIT_MS });
    expect(update.start).toBe(exit.start + exit.duration);
    expect(enter.start).toBe(update.start + update.duration);
    expect(links.start).toBe(enter.start + enter.duration);
    expect(plan.flowsStartMs).toBe(links.start + links.duration);
  });

  it("exits finish before anything moves", () => {
    const mid = sampleTransition(plan, TIMING.EXIT_MS / 2);
    const c = mid.entities.find((e) => e.id === "c");
    const b = mid.entities.find((e) => e.id === "b");
    expect(c?.exiting).toBe(true);
    expect(c?.opacity).toBeGreaterThan(0);
    expect(c?.opacity).toBeLessThan(1);
    expect(b?.center).toEqual(cellCenter(geo, 2, 1));
    expect(b?.data.status).toBe("idle");
    const after = sampleTransition(plan, TIMING.EXIT_MS);
    expect(after.entities.find((e) => e.id === "c")).toBeUndefined();
    expect(after.links.find((x) => x.id === "b-c")).toBeUndefined();
  });

  it("a connection leaving with its component fades during the exit phase", () => {
    const mid = sampleTransition(plan, TIMING.EXIT_MS / 2);
    expect(mid.links.find((x) => x.id === "b-c")?.opacity).toBeLessThan(1);
  });

  it("links follow a moving component mid-transition", () => {
    const t = plan.phases.update.start + plan.phases.update.duration / 2;
    const frame = sampleTransition(plan, t);
    const b = frame.entities.find((e) => e.id === "b");
    const start = cellCenter(geo, 2, 1);
    const target = cellCenter(geo, 2, 2);
    expect(b?.center.y).toBeGreaterThan(start.y);
    expect(b?.center.y).toBeLessThan(target.y);
    expect(b?.data.status).toBe("active");
    const ab = frame.links.find((x) => x.id === "a-b");
    expect(ab?.to.y).toBeGreaterThan(start.y);
  });

  it("new components fade in with a NEW marker; links appear only after they are in place", () => {
    const duringEnter = sampleTransition(plan, plan.phases.enter.start + 10);
    const d = duringEnter.entities.find((e) => e.id === "d");
    expect(d?.isNew).toBe(true);
    expect(d?.opacity).toBeLessThan(1);
    expect(duringEnter.links.find((x) => x.id === "b-d")?.drawn).toBe(0);
    const done = sampleTransition(plan, plan.totalMs);
    expect(done.entities.find((e) => e.id === "d")?.opacity).toBe(1);
    expect(done.links.find((x) => x.id === "b-d")?.drawn).toBe(1);
  });

  it("entering components are staggered in reading order, capped", () => {
    const many = scene({
      entities: Array.from({ length: 10 }, (_, i) => entity(`e${i}`, "generic", i % 5, Math.floor(i / 5))),
    });
    const p = planTransition(diffScenes(scene(), many), geo, TIMING, { instant: false });
    expect(p.enterDelays.get("e0")).toBe(0);
    expect(p.enterDelays.get("e1")).toBe(TIMING.ENTER_STAGGER_MS);
    expect(p.enterDelays.get("e9")).toBe(TIMING.ENTER_STAGGER_CAP_MS);
    expect(p.phases.enter.duration).toBe(TIMING.ENTER_MS + TIMING.ENTER_STAGGER_CAP_MS);
  });

  it("a step with only metric changes starts flows immediately", () => {
    const same = exampleLesson.steps[6]?.scene ?? scene();
    const p = planTransition(diffScenes(same, same), geo, TIMING, { instant: false });
    expect(p.totalMs).toBe(0);
    expect(p.flowsStartMs).toBe(0);
  });

  it("deep links render the final frame at time zero", () => {
    const p = planTransition(diffScenes(s0, s1), geo, TIMING, { instant: true });
    const frame = sampleTransition(p, 0);
    expect(frame.entities.map((e) => e.id)).toEqual(["a", "b", "d"]);
    expect(frame.entities.every((e) => e.opacity === 1)).toBe(true);
    expect(frame.links.every((x) => x.drawn === 1)).toBe(true);
    expect(p.flowsStartMs).toBe(TIMING.FIRST_FLOW_DELAY_MS);
  });

  it("first render enters without NEW markers", () => {
    const p = planTransition(diffScenes(null, s0), geo, TIMING, { instant: true });
    expect(sampleTransition(p, 0).entities.some((e) => e.isNew)).toBe(false);
  });

  it("removed links between surviving components fade in the link phase; updated links switch then", () => {
    const a = entity("a", "client", 0, 0);
    const b = entity("b", "service", 2, 0);
    const c = entity("c", "llm", 2, 2);
    const prev = scene({ entities: [a, b, c], links: [link("a", "b"), link("b", "c")] });
    const next = scene({
      entities: [a, b, { ...c, status: "muted" }],
      links: [{ ...link("a", "b"), style: "broken" }],
    });
    const p = planTransition(diffScenes(prev, next), geo, TIMING, { instant: false });
    expect(p.phases.link).toEqual({ start: TIMING.UPDATE_MS, duration: TIMING.LINK_MS });
    expect(sampleTransition(p, 10).links.find((x) => x.id === "a-b")?.data.style).toBe("solid");
    const mid = sampleTransition(p, p.phases.link.start + TIMING.LINK_MS / 2);
    expect(mid.links.find((x) => x.id === "a-b")?.data.style).toBe("broken");
    expect(mid.links.find((x) => x.id === "b-c")?.opacity).toBeLessThan(1);
    expect(sampleTransition(p, p.totalMs).links.find((x) => x.id === "b-c")).toBeUndefined();
  });

  it("re-routed links redraw", () => {
    const a = entity("a", "client", 0, 0);
    const b = entity("b", "service", 2, 0);
    const p = planTransition(
      diffScenes(
        scene({ entities: [a, b], links: [link("a", "b")] }),
        scene({ entities: [a, b], links: [{ ...link("a", "b"), source: "b", target: "a" }] }),
      ),
      geo,
      TIMING,
      { instant: false },
    );
    expect(sampleTransition(p, TIMING.LINK_MS / 2).links[0]?.drawn).toBeLessThan(1);
  });

  it("groups fade in and out and follow their members", () => {
    const recap = exampleLesson.steps[7]?.scene ?? scene();
    const before = exampleLesson.steps[6]?.scene ?? scene();
    const into = planTransition(diffScenes(before, recap), geo, TIMING, { instant: false });
    expect(sampleTransition(into, into.phases.enter.start).groups[0]?.opacity).toBe(0);
    expect(sampleTransition(into, into.totalMs).groups[0]?.opacity).toBe(1);
    const out = planTransition(diffScenes(recap, before), geo, TIMING, { instant: false });
    expect(sampleTransition(out, 50).groups[0]?.opacity).toBeLessThan(1);
    expect(sampleTransition(out, TIMING.EXIT_MS).groups).toEqual([]);

    const a = entity("a", "client", 0, 0);
    const b = entity("b", "client", 1, 0);
    const moved = planTransition(
      diffScenes(
        scene({ entities: [a, b], groups: [group("g", "G", ["a"])] }),
        scene({ entities: [{ ...a, row: 2 }, b], groups: [group("g", "G2", ["a", "b"])] }),
      ),
      geo,
      TIMING,
      { instant: false },
    );
    const g = sampleTransition(moved, moved.totalMs).groups[0];
    expect(g?.data.label).toBe("G2");
    expect(g?.rect.h).toBeGreaterThan(104);
    const kept = planTransition(
      diffScenes(
        scene({ entities: [a], groups: [group("g", "G", ["a"])] }),
        scene({ entities: [{ ...a, col: 3 }], groups: [group("g", "G", ["a"])] }),
      ),
      geo,
      TIMING,
      { instant: false },
    );
    expect(sampleTransition(kept, kept.totalMs).groups[0]?.rect.x).toBe(geo.pad + 3 * geo.cellW + 8);
  });

  it("final centres are the target cells", () => {
    expect(finalCentres(plan).get("b")).toEqual(cellCenter(geo, 2, 2));
  });
});
