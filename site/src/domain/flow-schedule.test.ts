import { entity, exampleLesson, fallbackLesson, flow, link, scene } from "./__fixtures__/builders";
import { cellCenter, gridGeometry } from "./geometry";
import {
  activeWire,
  easeToken,
  hopDuration,
  orderMarkers,
  sampleFlows,
  scheduleFlows,
  sequenceItems,
  tokenLabelOpacity,
} from "./flow-schedule";
import { TIMING } from "./timing";

const geo = gridGeometry({ cols: 5, rows: 3 });
const stepScene = (i: number) => exampleLesson.steps[i]?.scene ?? scene();
const centresOf = (s: ReturnType<typeof scene>) =>
  new Map(s.entities.map((e) => [e.id, cellCenter(geo, e.col, e.row)]));
const hop = TIMING.HOP_MS + TIMING.ARRIVE_MS;

describe("flow schedule", () => {
  it("flows with the same order travel together", () => {
    const s = scheduleFlows(fallbackLesson().steps[1]?.scene.flows ?? [], TIMING);
    const fallback = s.flows.find((f) => f.flow.id === "fallback");
    const trace = s.flows.find((f) => f.flow.id === "trace");
    expect(fallback?.startMs).toBe(trace?.startMs);
  });

  it("the next order waits for the slowest flow of the previous one", () => {
    const s = scheduleFlows(
      [flow("long", ["a", "b", "c"], 0), flow("short", ["a", "b"], 0), flow("then", ["c", "b"], 1)],
      TIMING,
    );
    const then = s.flows.find((f) => f.flow.id === "then");
    expect(then?.startMs).toBe(2 * TIMING.HOP_MS + TIMING.ARRIVE_MS + TIMING.GROUP_GAP_MS);
  });

  it("order gaps do not add waiting time", () => {
    const s = scheduleFlows([flow("a", ["a", "b"], 0), flow("b", ["b", "a"], 7)], TIMING);
    expect(s.flows[1]?.startMs).toBe(hop + TIMING.GROUP_GAP_MS);
  });

  it("the validate-and-retry step plays seven orders then pauses before looping", () => {
    const s = scheduleFlows(stepScene(3).flows, TIMING);
    expect(s.groups).toHaveLength(7);
    expect(s.cycleMs).toBe(7 * hop + 6 * TIMING.GROUP_GAP_MS + TIMING.LOOP_PAUSE_MS);
    expect(s.groups[6]?.startMs).toBe(6 * (hop + TIMING.GROUP_GAP_MS));
  });

  it("the sequence loops after a pause", () => {
    const s = scheduleFlows(stepScene(0).flows, TIMING);
    const centres = centresOf(stepScene(0));
    const first = sampleFlows(s, 100, centres, geo);
    const looped = sampleFlows(s, s.cycleMs + 100, centres, geo);
    expect(looped).toEqual(first);
    expect(sampleFlows(s, s.cycleMs - 10, centres, geo)).toEqual([]);
  });

  it("a step without flows does not loop", () => {
    const s = scheduleFlows(stepScene(7).flows, TIMING);
    expect(s.cycleMs).toBe(0);
    expect(sampleFlows(s, 500, centresOf(stepScene(7)), geo)).toEqual([]);
    expect(activeWire(s, 500)).toEqual([]);
  });

  it("an error token stops at the last component with a failure marker", () => {
    const s = scheduleFlows(stepScene(0).flows, TIMING);
    const parse = s.flows.find((f) => f.flow.id === "parse");
    const frames = sampleFlows(s, (parse?.travelEndMs ?? 0) + 10, centresOf(stepScene(0)), geo);
    expect(frames).toEqual([expect.objectContaining({ flowId: "parse", phase: "fail", entityId: "validator" })]);
  });

  it("successful tokens end with an arrival marker", () => {
    const s = scheduleFlows(stepScene(0).flows, TIMING);
    const frames = sampleFlows(s, TIMING.HOP_MS + 10, centresOf(stepScene(0)), geo);
    expect(frames[0]?.phase).toBe("arrive");
    expect(frames[0]?.entityId).toBe("app");
  });

  it("a travelling token moves along its hop with a tail behind it", () => {
    const s = scheduleFlows(stepScene(0).flows, TIMING);
    const [frame] = sampleFlows(s, TIMING.HOP_MS / 2, centresOf(stepScene(0)), geo);
    const user = cellCenter(geo, 0, 1);
    const app = cellCenter(geo, 2, 1);
    expect(frame?.phase).toBe("travel");
    expect(frame?.point.x).toBeGreaterThan(user.x);
    expect(frame?.point.x).toBeLessThan(app.x);
    expect(frame?.tail.x).toBeLessThan(frame?.point.x ?? 0);
    expect(frame?.point.y).toBe(user.y);
  });

  it("multi-hop flows walk each hop in turn", () => {
    const s = scheduleFlows(fallbackLesson().steps[1]?.scene.flows ?? [], TIMING);
    const answer = s.flows.find((f) => f.flow.id === "answer");
    const centres = centresOf(fallbackLesson().steps[1]?.scene ?? scene());
    const second = sampleFlows(s, (answer?.startMs ?? 0) + TIMING.HOP_MS * 1.5, centres, geo);
    expect(second.find((f) => f.flowId === "answer")?.entityId).toBe("client");
  });

  it("a measured 40 ms hop is clamped to the minimum visual speed", () => {
    const lookup = stepScene(6).flows.find((f) => f.id === "lookup");
    expect(lookup && hopDuration(lookup, TIMING)).toBe(TIMING.HOP_MIN_MS);
    expect(hopDuration(flow("slow", ["a", "b"], 0, "request", { duration_ms: 50_000 }), TIMING)).toBe(
      TIMING.HOP_MAX_MS,
    );
    expect(hopDuration(flow("ref", ["a", "b"], 0, "request", { duration_ms: 500 }), TIMING)).toBe(TIMING.HOP_MS);
  });

  it("opposite tokens on the same link do not overlap", () => {
    const s0 = scene({
      entities: [entity("a", "client", 0, 1), entity("b", "service", 2, 1)],
      links: [link("a", "b", { arrow: "both" })],
      flows: [flow("there", ["a", "b"], 0), flow("back", ["b", "a"], 0, "response")],
    });
    const s = scheduleFlows(s0.flows, TIMING);
    const frames = sampleFlows(s, 100, centresOf(s0), geo);
    const there = frames.find((f) => f.flowId === "there");
    const back = frames.find((f) => f.flowId === "back");
    expect(there?.point.y).not.toBe(back?.point.y);
    expect(Math.abs((there?.point.y ?? 0) - (back?.point.y ?? 0))).toBe(8);
  });

  it("the Wire readout shows the group that is playing", () => {
    const s = scheduleFlows(stepScene(6).flows, TIMING);
    const lookup = s.flows.find((f) => f.flow.id === "lookup");
    expect(activeWire(s, (lookup?.startMs ?? 0) + 10).map((f) => f.label)).toEqual(["similarity search"]);
    expect(activeWire(s, s.cycleMs - 1)).toEqual([]);
  });

  it("missing entities are skipped instead of crashing", () => {
    const s = scheduleFlows([flow("x", ["ghost", "other"], 0)], TIMING);
    expect(sampleFlows(s, 10, new Map(), geo)).toEqual([]);
    expect(sampleFlows(s, TIMING.HOP_MS + 10, new Map(), geo)).toEqual([]);
  });

  it("token easing is symmetric", () => {
    expect(easeToken(0)).toBe(0);
    expect(easeToken(1)).toBe(1);
    expect(easeToken(0.25) + easeToken(0.75)).toBeCloseTo(1);
  });

  it("a token's label fades near both ends of a hop so it never covers a component's name", () => {
    expect(tokenLabelOpacity(0)).toBe(0);
    expect(tokenLabelOpacity(0.5)).toBe(1);
    expect(tokenLabelOpacity(1)).toBe(0);
    expect(tokenLabelOpacity(0.9)).toBeGreaterThan(0);
    expect(tokenLabelOpacity(0.9)).toBeLessThan(1);
  });
});

describe("sequence list", () => {
  it("step 1 reads in order for screen readers and reduced motion (scenario 8)", () => {
    const items = sequenceItems(stepScene(0));
    expect(items.map((i) => [i.pathLabels.join(" to "), i.kind, i.label])).toEqual([
      ["User to App", "request", null],
      ["App to LLM", "request", "reply only with JSON"],
      ["LLM to App", "response", null],
      ["App to json.loads", "error", "JSONDecodeError"],
    ]);
    expect(items.map((i) => i.ordinal)).toEqual([1, 2, 3, 4]);
  });

  it("equal orders share an ordinal", () => {
    const items = sequenceItems(fallbackLesson().steps[1]?.scene ?? scene());
    expect(items.map((i) => i.ordinal)).toEqual([1, 2, 3, 3, 4]);
  });

  it("reduced motion marks each hop with its ordinal, spread along shared links", () => {
    const s = stepScene(0);
    const markers = orderMarkers(s, centresOf(s), geo);
    expect(markers.map((m) => m.ordinal)).toEqual([1, 2, 3, 4]);
    const appLlm = markers.filter((m) => m.ordinal === 2 || m.ordinal === 3);
    expect(appLlm[0]?.point.x).not.toBe(appLlm[1]?.point.x);
    expect(orderMarkers(scene({ flows: [flow("x", ["a", "b"], 0)] }), new Map(), geo)).toEqual([]);
  });
});
