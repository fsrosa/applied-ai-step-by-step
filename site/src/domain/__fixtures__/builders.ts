/**
 * Test builders: the contract's example lesson plus variants it does not cover
 * (null metrics, moves, exits, broken links, fan-out, event flows, large grids).
 * Every builder returns a lesson that satisfies the contract rules.
 */
import type {
  Badge,
  Entity,
  EntityKind,
  EntityStatus,
  Flow,
  FlowKind,
  Group,
  Lesson,
  Link,
  LinkArrow,
  LinkStyle,
  MetricDef,
  Scene,
  Step,
} from "@contract/lesson";
import type { Catalog } from "@contract/catalog";
import exampleJson from "../../../../contract/fixtures/structured-outputs-tool-calling.example.json";
import catalogJson from "../../../../lessons/catalog.json";

export const exampleLesson = exampleJson as unknown as Lesson;
export const v1Catalog = catalogJson as unknown as Catalog;

export function entity(id: string, kind: EntityKind, col: number, row: number, extra: Partial<Entity> = {}): Entity {
  return { id, kind, label: extra.label ?? id, sublabel: null, col, row, status: "idle", badges: [], ...extra };
}

export function link(
  source: string,
  target: string,
  extra: { style?: LinkStyle; arrow?: LinkArrow; label?: string | null; id?: string } = {},
): Link {
  return {
    id: extra.id ?? `${source}-${target}`,
    source,
    target,
    label: extra.label ?? null,
    style: extra.style ?? "solid",
    arrow: extra.arrow ?? "end",
  };
}

export function flow(
  id: string,
  path: string[],
  order: number,
  kind: FlowKind = "request",
  extra: Partial<Flow> = {},
): Flow {
  return { id, path, kind, order, label: null, payload: null, duration_ms: null, ...extra };
}

export function scene(parts: Partial<Scene> = {}): Scene {
  return { entities: [], links: [], flows: [], groups: [], ...parts };
}

export function badge(text: string, tone: Badge["tone"] = "neutral"): Badge {
  return { text, tone };
}

export function group(id: string, label: string, members: string[]): Group {
  return { id, label, members };
}

export const metricDefs: MetricDef[] = [
  {
    id: "success_rate",
    label: "Success rate",
    description: "Share of tasks completed correctly.",
    format: "percent",
    precision: 0,
    unit: null,
    better: "up",
  },
  {
    id: "latency_p50_ms",
    label: "Latency p50",
    description: "Median end-to-end latency.",
    format: "duration_ms",
    precision: 0,
    unit: null,
    better: "down",
  },
];

export function step(id: string, sceneValue: Scene, extra: Partial<Step> = {}): Step {
  return {
    id,
    short: id.slice(0, 20),
    chapter: "technique",
    title: `Step ${id}`,
    body: [`Body of ${id}.`],
    callout: null,
    changes: [],
    code: null,
    in_production: [],
    metrics: { success_rate: 0.5, latency_p50_ms: 900 },
    measurement: { variant: id.replace(/-/g, "_"), sample_size: 50 },
    trace_url: null,
    scene: sceneValue,
    ...extra,
  };
}

export function lesson(id: string, steps: Step[], extra: Partial<Lesson> = {}): Lesson {
  const first = steps[0];
  const last = steps[steps.length - 1];
  const fixed = steps.map((s, i) => {
    const chapter: Step["chapter"] = i === 0 ? "problem" : i === steps.length - 1 ? "recap" : s.chapter;
    return { ...s, chapter, in_production: i === 1 ? ["Generic production note."] : s.in_production };
  });
  return {
    schema_version: 1,
    id,
    title: `Lesson ${id}`,
    summary: `A builder lesson named ${id} for tests.`,
    level: "intermediate",
    minutes: 5,
    layout: { cols: 5, rows: 3 },
    metrics: metricDefs,
    goals: [
      { text: "See the problem", step: first?.id ?? "a" },
      { text: "See the recap", step: last?.id ?? "a" },
    ],
    steps: fixed,
    provenance: {
      placeholder: false,
      run_date: "2026-11-20",
      lab_commit: "3f9c2ab",
      models: [{ role: "generator", name: "deepseek-v4.1-flash" }],
      datasets: [
        {
          name: "Example dataset",
          url: "https://huggingface.co/datasets/example/example",
          license: "Apache-2.0",
          subset: null,
          sample_size: 50,
          revision: "61fc0608cfd831fcfbbaa676ebdfef0ed963eeda",
        },
      ],
      notes: null,
    },
    ...extra,
  };
}

/** Three steps where `b` moves, `c` exits with its link, and `d` enters; first step not measured. */
export function movesAndExitsLesson(): Lesson {
  const a = entity("a", "client", 0, 1);
  const b = entity("b", "service", 2, 1);
  const c = entity("c", "llm", 4, 1);
  const d = entity("d", "cache", 4, 0);
  return lesson("moves-and-exits", [
    step(
      "start",
      scene({ entities: [a, b, c], links: [link("a", "b"), link("b", "c")], flows: [flow("f1", ["a", "b", "c"], 0)] }),
      {
        metrics: { success_rate: null, latency_p50_ms: null },
        measurement: null,
      },
    ),
    step(
      "middle",
      scene({
        entities: [a, { ...b, col: 2, row: 2, status: "active" }, d],
        links: [link("a", "b"), link("b", "d", { style: "dashed" })],
        flows: [flow("f2", ["a", "b"], 0), flow("f3", ["b", "d"], 1, "event")],
      }),
      { metrics: { success_rate: 0.7, latency_p50_ms: 1150 } },
    ),
    step("end", scene({ entities: [a, { ...b, col: 2, row: 2 }, d], links: [link("a", "b"), link("b", "d")] }), {
      metrics: { success_rate: 0.75, latency_p50_ms: 1100 },
    }),
  ]);
}

/** Lesson 8 pattern: a broken primary with an error flow, then a fallback request; fan-out by equal order. */
export function fallbackLesson(): Lesson {
  const ents = [
    entity("client", "client", 0, 1),
    entity("gateway", "gateway", 2, 1, { status: "active" }),
    entity("primary", "llm", 4, 0, { status: "error", badges: [badge("down", "bad")] }),
    entity("backup", "llm", 4, 2, { status: "active" }),
    entity("traces", "observability", 2, 0),
  ];
  const links = [
    link("client", "gateway", { arrow: "both" }),
    link("gateway", "primary", { style: "broken" }),
    link("gateway", "backup", { arrow: "both" }),
    link("gateway", "traces", { style: "dashed" }),
  ];
  const flows = [
    flow("ask", ["client", "gateway"], 0),
    flow("try-primary", ["gateway", "primary"], 1, "error", { label: "connection refused" }),
    flow("fallback", ["gateway", "backup"], 2, "request", { label: "fallback" }),
    flow("trace", ["gateway", "traces"], 2, "event"),
    flow("answer", ["backup", "gateway", "client"], 3, "response"),
  ];
  return lesson("gateway-fallback", [
    step("problem", scene({ entities: ents.slice(0, 3), links: links.slice(0, 2), flows: flows.slice(0, 2) })),
    step(
      "fallback",
      scene({ entities: ents, links, flows, groups: [group("models", "Models", ["primary", "backup"])] }),
    ),
    step("recap", scene({ entities: ents, links })),
  ]);
}

export function allStatuses(): EntityStatus[] {
  return ["idle", "active", "warning", "error", "muted"];
}
