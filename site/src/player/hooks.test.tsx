// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { exampleLesson } from "../domain/__fixtures__/builders";
import { chipModels } from "../domain/metrics";
import { TIMING } from "../domain/timing";
import { installDom } from "../islands/test-dom";
import { useMetricTween } from "./useMetricTween";
import { useReducedMotion } from "./useReducedMotion";
import { useStageClock } from "./useStageClock";

let callbacks = new Map<number, FrameRequestCallback>();
let nextId = 1;

function frame(now: number) {
  const due = callbacks;
  callbacks = new Map();
  act(() => due.forEach((cb) => cb(now)));
}

beforeEach(() => {
  installDom();
  callbacks = new Map();
  vi.stubGlobal("requestAnimationFrame", (cb: FrameRequestCallback) => {
    callbacks.set(nextId, cb);
    return nextId++;
  });
  vi.stubGlobal("cancelAnimationFrame", (id: number) => callbacks.delete(id));
});

afterEach(() => vi.unstubAllGlobals());

describe("stage clock", () => {
  it("counts time only while running", () => {
    const { result, rerender } = renderHook(({ running }) => useStageClock("s1", running, null), {
      initialProps: { running: true },
    });
    frame(1000);
    frame(1016);
    frame(1032);
    expect(result.current).toBe(32);

    rerender({ running: false });
    expect(callbacks.size).toBe(0);
    rerender({ running: true });
    frame(5000);
    frame(5016);
    expect(result.current).toBe(48);
  });

  it("a long gap between frames counts as one capped frame, so a resumed tab does not jump ahead", () => {
    const { result } = renderHook(() => useStageClock("s1", true, null));
    frame(0);
    frame(3000);
    expect(result.current).toBe(64);
  });

  it("stops scheduling frames once the transition has settled", () => {
    const { result } = renderHook(() => useStageClock("s1", true, 40));
    frame(0);
    frame(30);
    frame(60);
    expect(result.current).toBe(60);
    expect(callbacks.size).toBe(0);
  });

  it("restarts from zero when the step changes", () => {
    const { result, rerender } = renderHook(({ key }) => useStageClock(key, true, null), {
      initialProps: { key: "s1" },
    });
    frame(0);
    frame(50);
    expect(result.current).toBe(50);
    rerender({ key: "s2" });
    expect(result.current).toBe(0);
  });
});

describe("metric tween", () => {
  const before = chipModels(exampleLesson, 0);
  const after = chipModels(exampleLesson, 1);
  const i = after.findIndex((c, k) => c.value !== null && before[k]?.value != null && c.value !== before[k]?.value);

  it("the example lesson has a metric that changes between the first two steps", () => {
    expect(i).toBeGreaterThanOrEqual(0);
  });

  it("passes through intermediate values and lands on the step's value", () => {
    vi.spyOn(performance, "now").mockReturnValue(0);
    const { result, rerender } = renderHook(({ chips }) => useMetricTween(chips, 0, false), {
      initialProps: { chips: before },
    });
    rerender({ chips: after });
    expect(result.current[i]?.changed).toBe(true);
    frame(TIMING.METRIC_TWEEN_MS / 2);
    const mid = result.current[i]?.display;
    expect(mid).not.toBe(before[i]?.display);
    expect(mid).not.toBe(after[i]?.display);
    frame(TIMING.METRIC_TWEEN_MS);
    expect(result.current[i]?.display).toBe(after[i]?.display);
  });

  it("swaps instantly under reduced motion", () => {
    const { result, rerender } = renderHook(({ chips }) => useMetricTween(chips, 0, true), {
      initialProps: { chips: before },
    });
    rerender({ chips: after });
    expect(result.current[i]?.display).toBe(after[i]?.display);
    expect(callbacks.size).toBe(0);
  });
});

describe("reduced motion", () => {
  it("follows the system setting", () => {
    installDom({ reducedMotion: true });
    expect(renderHook(() => useReducedMotion()).result.current).toBe(true);
    installDom({ reducedMotion: false });
    expect(renderHook(() => useReducedMotion()).result.current).toBe(false);
  });
});
