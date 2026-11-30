import { exampleLesson } from "./__fixtures__/builders";
import {
  chapterSegments,
  goalsReached,
  initialPlayerState,
  keyToAction,
  type KeyInput,
  type PlayerAction,
  type PlayerState,
  playerReducer,
  resolveStepIndex,
  stepSearch,
  swipeToAction,
} from "./player";

const N = exampleLesson.steps.length;
const run = (state: PlayerState, ...actions: PlayerAction[]) => actions.reduce((s, a) => playerReducer(s, a, N), state);
const key = (k: string, extra: Partial<KeyInput> = {}): KeyInput => ({
  key: k,
  altKey: false,
  ctrlKey: false,
  metaKey: false,
  targetIsEditable: false,
  focusOnStageOrBody: false,
  dialogOpen: false,
  ...extra,
});

describe("player state", () => {
  it("→ four times then ← once ends on step 4 with an animated transition", () => {
    const s = run(
      initialPlayerState(),
      { type: "next" },
      { type: "next" },
      { type: "next" },
      { type: "next" },
      { type: "prev" },
    );
    expect(s.index).toBe(3);
    expect(s.from).toBe(4);
    expect(s.instant).toBe(false);
    expect(s.runId).toBe(5);
  });

  it("→ on the last step and ← on the first step do nothing", () => {
    const start = initialPlayerState();
    expect(run(start, { type: "prev" })).toBe(start);
    const last = run(start, { type: "last" });
    expect(run(last, { type: "next" })).toBe(last);
  });

  it("Home and End jump without animating intermediate steps", () => {
    const end = run(initialPlayerState(), { type: "last" });
    expect(end.index).toBe(N - 1);
    expect(end.instant).toBe(true);
    expect(end.from).toBeNull();
    expect(run(end, { type: "first" }).index).toBe(0);
  });

  it("a deep link renders the target directly", () => {
    const s = run(initialPlayerState(), { type: "go", index: 5, source: "url" });
    expect(s).toMatchObject({ index: 5, from: null, instant: true });
  });

  it("clicking an adjacent step animates, a far one renders directly", () => {
    const s = run(initialPlayerState(2), { type: "go", index: 3, source: "user" });
    expect(s).toMatchObject({ from: 2, instant: false });
    const far = run(s, { type: "go", index: 6, source: "user" });
    expect(far).toMatchObject({ from: null, instant: true });
  });

  it("out-of-range and same-step requests are ignored", () => {
    const s = initialPlayerState(2);
    expect(run(s, { type: "go", index: 99, source: "user" })).toBe(s);
    expect(run(s, { type: "go", index: -1, source: "url" })).toBe(s);
    expect(run(s, { type: "go", index: 2, source: "user" })).toBe(s);
  });

  it("pause persists across step changes", () => {
    const s = run(initialPlayerState(3), { type: "togglePause" }, { type: "next" });
    expect(s.paused).toBe(true);
    expect(s.index).toBe(4);
    expect(run(s, { type: "togglePause" }).paused).toBe(false);
  });

  it("replay re-runs the transition from the previous step", () => {
    const s = run(initialPlayerState(4), { type: "replay" });
    expect(s).toMatchObject({ index: 4, from: 3, instant: false, runId: 1 });
    const first = run(initialPlayerState(0), { type: "replay" });
    expect(first).toMatchObject({ from: null, instant: true, runId: 1 });
  });
});

describe("step URLs", () => {
  it("resolves a known step id", () => {
    expect(resolveStepIndex(exampleLesson, "?step=tool-sprawl")).toBe(5);
  });

  it("an unknown or missing step id opens step 1", () => {
    expect(resolveStepIndex(exampleLesson, "?step=nope")).toBe(0);
    expect(resolveStepIndex(exampleLesson, "")).toBe(0);
  });

  it("the first step has a clean URL, later steps carry their id", () => {
    expect(stepSearch(exampleLesson, 0)).toBe("");
    expect(stepSearch(exampleLesson, 3)).toBe("?step=validate-and-retry");
    expect(stepSearch(exampleLesson, 42)).toBe("");
  });
});

describe("keyboard and gestures", () => {
  it("maps arrows, Home, End, R, P and ?", () => {
    expect(keyToAction(key("ArrowRight"))).toEqual({ type: "next" });
    expect(keyToAction(key("ArrowLeft"))).toEqual({ type: "prev" });
    expect(keyToAction(key("Home"))).toEqual({ type: "first" });
    expect(keyToAction(key("End"))).toEqual({ type: "last" });
    expect(keyToAction(key("R"))).toEqual({ type: "replay" });
    expect(keyToAction(key("p"))).toEqual({ type: "togglePause" });
    expect(keyToAction(key("?"))).toEqual({ type: "help" });
    expect(keyToAction(key("x"))).toBeNull();
  });

  it("shortcuts do nothing with a modifier, in an editable field or with a dialog open", () => {
    expect(keyToAction(key("ArrowRight", { metaKey: true }))).toBeNull();
    expect(keyToAction(key("ArrowRight", { altKey: true }))).toBeNull();
    expect(keyToAction(key("ArrowRight", { ctrlKey: true }))).toBeNull();
    expect(keyToAction(key("ArrowRight", { targetIsEditable: true }))).toBeNull();
    expect(keyToAction(key("ArrowRight", { dialogOpen: true }))).toBeNull();
  });

  it("Space pauses only when focus is on the stage or the page body", () => {
    expect(keyToAction(key(" "))).toBeNull();
    expect(keyToAction(key(" ", { focusOnStageOrBody: true }))).toEqual({ type: "togglePause" });
  });

  it("a horizontal swipe steps, a vertical scroll does not", () => {
    expect(swipeToAction(-80, 10)).toEqual({ type: "next" });
    expect(swipeToAction(80, 10)).toEqual({ type: "prev" });
    expect(swipeToAction(30, 0)).toBeNull();
    expect(swipeToAction(-60, 40)).toBeNull();
  });
});

describe("goals and chapters", () => {
  it("goals tick off as the reader reaches their steps", () => {
    expect(goalsReached(exampleLesson, 0)).toEqual([true, false, false, false, false]);
    expect(goalsReached(exampleLesson, 3)).toEqual([true, true, true, false, false]);
    expect(goalsReached(exampleLesson, 7)).toEqual([true, true, true, true, true]);
  });

  it("groups steps into contiguous chapter segments", () => {
    expect(chapterSegments(exampleLesson).map((c) => [c.label, c.start, c.end])).toEqual([
      ["Problem", 0, 0],
      ["Technique", 1, 4],
      ["Trade-off", 5, 5],
      ["Technique", 6, 6],
      ["Recap", 7, 7],
    ]);
  });
});
