import type { MetricDef } from "@contract/lesson";
import vectors from "../../../contract/fixtures/format-vectors.json";
import { exampleLesson, movesAndExitsLesson } from "./__fixtures__/builders";
import {
  chipModels,
  decimalOf,
  formatMetricDelta,
  formatMetricValue,
  formatNumber,
  metricDelta,
  tweenNumber,
} from "./metrics";

const def = (id: string): MetricDef => {
  const found = exampleLesson.metrics.find((m) => m.id === id);
  if (!found) throw new Error(id);
  return found;
};
const parseFailures = def("parse_failure_rate");
const correctCalls = def("success_rate");
const latency = def("latency_p50_ms");
const tokens = def("tokens_per_request");
const cost = def("cost_per_1k_usd");
const calls = def("llm_calls_per_request");

describe("the contract's shared formatting vectors", () => {
  for (const v of vectors as unknown as { case: string; value: number | null; metric: MetricDef; expected: string }[]) {
    it(v.case, () => {
      expect(formatMetricValue(v.metric, v.value)).toBe(v.expected);
    });
  }
});

describe("metric values read as a person would round the printed number", () => {
  it.each([
    [parseFailures, 0.015, "1.5%"],
    [latency, 1180, "1.2 s"],
    [latency, 1150, "1.2 s"],
    [latency, 2650, "2.7 s"],
    [latency, 999, "999 ms"],
    [cost, 0.31, "$0.31"],
    [tokens, 1450, "1,450 tokens"],
    [calls, 2.1, "2.10 calls"],
    [correctCalls, null, "\u2014"],
  ] as const)("%s %s → %s", (metric, value, expected) => {
    expect(formatMetricValue(metric, value)).toBe(expected);
  });

  it("1.005 dollars rounds up to $1.01", () => {
    expect(formatMetricValue({ ...cost, precision: 2 }, 1.005)).toBe("$1.01");
  });

  it("0.145 at one decimal percent is 14.5%", () => {
    expect(formatMetricValue(parseFailures, 0.145)).toBe("14.5%");
  });

  it("a tiny exponent-form cost rounds to zero with all its decimals", () => {
    expect(formatMetricValue({ ...cost, precision: 6 }, 1e-7)).toBe("$0.000000");
  });

  it("the number primitive groups thousands and never prints negative zero", () => {
    expect(formatNumber(1234567.891, 2)).toBe("1,234,567.89");
    expect(formatNumber(-0.0001, 2)).toBe("0.00");
    expect(formatNumber(-12.5, 0)).toBe("-13");
    expect(formatNumber(1.5e21, 0)).toBe("1,500,000,000,000,000,000,000");
  });

  it("decimal representation keeps the printed digits", () => {
    expect(decimalOf(0.1)).toEqual({ negative: false, digits: "1", exp: -1 });
    expect(decimalOf(1e-7)).toEqual({ negative: false, digits: "1", exp: -7 });
    expect(decimalOf(-0)).toEqual({ negative: false, digits: "0", exp: 0 });
  });
});

describe("metric deltas", () => {
  it("fewer parse failures is an improvement, read in percentage points", () => {
    const d = metricDelta(parseFailures, 0.12, 0.015, false);
    expect(d?.classification).toBe("improved");
    expect(d?.direction).toBe("down");
    expect(d?.rawValue).toBe(-0.105);
    expect(d && formatMetricDelta(parseFailures, d)).toBe("\u221210.5 pp");
  });

  it("higher latency is a regression", () => {
    const d = metricDelta(latency, 2210, 2650, false);
    expect(d?.classification).toBe("regressed");
    expect(d && formatMetricDelta(latency, d)).toBe("+440 ms");
  });

  it("a 30 ms gain shows even when both values print as 1.2 s", () => {
    const d = metricDelta(latency, 1180, 1150, false);
    expect(d && formatMetricDelta(latency, d)).toBe("\u221230 ms");
    expect(d?.classification).toBe("improved");
  });

  it("no delta on the first step", () => {
    expect(metricDelta(correctCalls, 0.5, 0.6, true)).toBeNull();
  });

  it("no delta when the previous step was not measured", () => {
    expect(metricDelta(correctCalls, null, 0.6, false)).toBeNull();
    expect(metricDelta(correctCalls, 0.6, null, false)).toBeNull();
  });

  it("an unchanged value reads as zero", () => {
    const d = metricDelta(calls, 1, 1, false);
    expect(d?.classification).toBe("unchanged");
    expect(d && formatMetricDelta(calls, d)).toBe("0");
  });

  it("a tiny change that rounds to zero still shows as approximately zero", () => {
    const d = metricDelta(correctCalls, 0.61, 0.612, false);
    expect(d?.classification).toBe("improved");
    expect(d && formatMetricDelta(correctCalls, d)).toBe("\u22480");
  });

  it("cost and token deltas carry their currency but not their unit", () => {
    const c = metricDelta(cost, 0.71, 2.12, false);
    expect(c && formatMetricDelta(cost, c)).toBe("+$1.41");
    const t = metricDelta(tokens, 1450, 4900, false);
    expect(t && formatMetricDelta(tokens, t)).toBe("+3,450");
  });

  it("a delta above a second switches to seconds", () => {
    const d = metricDelta(latency, 1000, 2650, false);
    expect(d && formatMetricDelta(latency, d)).toBe("+1.7 s");
  });
});

describe("metric chips", () => {
  it("one chip per declared metric in declared order, no deltas on step 1", () => {
    const chips = chipModels(exampleLesson, 0);
    expect(chips.map((c) => c.id)).toEqual(exampleLesson.metrics.map((m) => m.id));
    expect(chips.every((c) => c.delta === null)).toBe(true);
    expect(chips[0]?.srText).toBe("Parse failures 12.0%");
  });

  it("step 2 compares with step 1 (scenario 6)", () => {
    const chips = chipModels(exampleLesson, 1);
    const byId = Object.fromEntries(chips.map((c) => [c.id, c]));
    expect(byId["parse_failure_rate"]?.deltaDisplay).toBe("\u221210.5 pp");
    expect(byId["parse_failure_rate"]?.srText).toBe("Parse failures 1.5%, down 10.5 percentage points, improved");
    expect(byId["success_rate"]?.deltaDisplay).toBe("+7 pp");
    expect(byId["success_rate"]?.delta?.classification).toBe("improved");
    expect(byId["tokens_per_request"]?.deltaDisplay).toBe("+30");
    expect(byId["tokens_per_request"]?.delta?.classification).toBe("regressed");
    expect(byId["tokens_per_request"]?.srText).toBe("Tokens / request 640 tokens, up 30 tokens, regressed");
    expect(byId["llm_calls_per_request"]?.delta?.classification).toBe("unchanged");
    expect(byId["latency_p50_ms"]?.display).toBe("1.2 s");
    expect(byId["latency_p50_ms"]?.deltaDisplay).toBe("\u221230 ms");
  });

  it("a deep link compares with the step just before, not the last viewed (scenario 4)", () => {
    const chips = chipModels(exampleLesson, 5);
    const byId = Object.fromEntries(chips.map((c) => [c.id, c]));
    expect(byId["success_rate"]?.deltaDisplay).toBe("\u221211 pp");
    expect(byId["success_rate"]?.delta?.classification).toBe("regressed");
    expect(byId["tokens_per_request"]?.deltaDisplay).toBe("+3,450");
    expect(byId["cost_per_1k_usd"]?.deltaDisplay).toBe("+$1.41");
    expect(byId["parse_failure_rate"]?.delta?.classification).toBe("unchanged");
    expect(byId["latency_p50_ms"]?.display).toBe("2.7 s");
  });

  it("a null metric shows a dash and no delta on that step and the next", () => {
    const l = movesAndExitsLesson();
    const first = chipModels(l, 0);
    expect(first[0]?.display).toBe("\u2014");
    expect(first[0]?.srText).toBe("Success rate not measured");
    const second = chipModels(l, 1);
    expect(second[0]?.display).toBe("70%");
    expect(second[0]?.delta).toBeNull();
    const third = chipModels(l, 2);
    expect(third[0]?.deltaDisplay).toBe("+5 pp");
  });

  it("chips carry the step's measurement for the tooltip", () => {
    expect(chipModels(exampleLesson, 1)[0]?.measurement).toEqual({ variant: "json_mode", sample_size: 200 });
  });

  it("an out-of-range step has no chips", () => {
    expect(chipModels(exampleLesson, 99)).toEqual([]);
  });
});

describe("tweening", () => {
  it("eases out from the displayed value to the target", () => {
    expect(tweenNumber(0, 100, 0)).toBe(0);
    expect(tweenNumber(0, 100, 1)).toBe(100);
    expect(tweenNumber(0, 100, 0.5)).toBeCloseTo(87.5);
    expect(tweenNumber(10, 0, 2)).toBe(0);
  });
});
