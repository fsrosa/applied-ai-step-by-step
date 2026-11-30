/**
 * Design QA lesson for `/dev/kitchen-sink` (preview only): every entity kind, status, badge tone,
 * link style, arrow mode, flow kind, callout kind and code language, plus groups that enter,
 * change and leave, moves and exits.
 */
import type { CodeLanguage, Entity, EntityKind, Lesson, Link, LinkArrow, LinkStyle, Step } from "@contract/lesson";
import { box, node, pill, snapshot, stepOf, token, wire } from "./fixtures/author";

const KINDS: EntityKind[] = [
  "client",
  "human",
  "service",
  "llm",
  "agent",
  "tool",
  "mcp_server",
  "gateway",
  "cache",
  "guardrail",
  "validator",
  "retriever",
  "search_index",
  "vector_db",
  "database",
  "embedder",
  "reranker",
  "processor",
  "ocr",
  "document",
  "dataset",
  "evaluator",
  "observability",
  "checkpointer",
  "queue",
  "generic",
];
const STATUSES = ["idle", "active", "warning", "error", "muted"] as const;
const TONES = ["neutral", "info", "good", "warning", "bad"] as const;
const STYLES: LinkStyle[] = ["solid", "dashed", "muted", "broken"];
const ARROWS: LinkArrow[] = ["end", "both", "none"];
const COLS = 8;

const base: Entity[] = KINDS.map((kind, i) =>
  node(kind.replace(/_/g, "-"), kind, i % COLS, Math.floor(i / COLS), {
    label: kind.replace(/_/g, " "),
    sublabel: i % 3 === 0 ? `kind ${kind}` : null,
  }),
);

function entitiesFor(stepIndex: number, omit: ReadonlySet<string> = new Set()): Entity[] {
  return base
    .filter((e) => !omit.has(e.id))
    .map((e, i) => {
      const status = STATUSES[(i + stepIndex) % STATUSES.length] ?? "idle";
      const tone = TONES[(i + stepIndex) % TONES.length] ?? "neutral";
      const badges = i < 12 ? [pill(`${tone} badge`, tone)] : i < 14 ? [pill("one", "info"), pill("two", "good")] : [];
      return { ...e, status: stepIndex >= 7 ? "idle" : status, badges };
    });
}

function linksFor(entities: Entity[], stepIndex: number): Link[] {
  const at = new Map(entities.map((e) => [`${e.col},${e.row}`, e]));
  const out: Link[] = [];
  for (const e of entities) {
    const right = at.get(`${e.col + 1},${e.row}`);
    if (!right) continue;
    const k = out.length + stepIndex;
    out.push(
      wire(e.id, right.id, {
        style: STYLES[k % STYLES.length] ?? "solid",
        arrow: ARROWS[k % ARROWS.length] ?? "end",
        label: k % 5 === 0 ? "label" : null,
      }),
    );
  }
  return out;
}

const FLOWS = [
  token("req", ["client", "human", "service"], 0, "request", { label: "request", payload: '{"q": "hello"}' }),
  token("res", ["service", "human"], 1, "response", { label: "response" }),
  token("evt", ["mcp-server", "gateway"], 0, "event", { label: "event" }),
  token("err", ["llm", "agent"], 2, "error", { label: "error" }),
  token("fast", ["guardrail", "validator"], 2, "request", { label: "measured 40 ms", duration_ms: 40 }),
];

const CODE: Record<CodeLanguage, string> = {
  python: 'def answer(q: str) -> str:\n    """Return a short answer."""\n    return llm.invoke(q).content',
  typescript: "export function total(xs: number[]): number {\n  return xs.reduce((a, b) => a + b, 0);\n}",
  json: '{\n  "model": "chat-small",\n  "temperature": 0,\n  "stream": false\n}',
  yaml: "router_settings:\n  num_retries: 0\n  timeout: 60",
  bash: "uv run lab run structured-outputs --max-usd 0.50\necho $?",
  sql: "SELECT id, embedding <=> $1 AS distance\nFROM chunks\nORDER BY distance\nLIMIT 6;",
  text: "Plain text keeps   spacing\nand <angle brackets> as typed.",
};
const LANGS = Object.keys(CODE) as CodeLanguage[];
const CALLOUTS = ["insight", "tip", "warning"] as const;

function sinkStep(i: number, chapter: Step["chapter"], omit: ReadonlySet<string>, extra: Partial<Step> = {}): Step {
  const entities = entitiesFor(i, omit).map((e) =>
    i === 1 && e.id === "queue"
      ? { ...e, col: 6, row: 3 }
      : i === 1 && e.id === "generic"
        ? { ...e, col: 7, row: 3 }
        : e,
  );
  const present = new Set(entities.map((e) => e.id));
  const lang = LANGS[i];
  return stepOf({
    id: `sink-${i + 1}`,
    short: `Sink ${i + 1}`,
    chapter,
    title: `Kitchen sink step ${i + 1}`,
    body: [
      "Inline formats: `code`, **strong**, *em*, [a link](https://example.com), and literal text like p95 < 2 s or a * b.",
      "Second paragraph to check spacing between paragraphs in the guide panel.",
    ],
    callout:
      i < 7 ? { kind: CALLOUTS[i % 3] ?? "insight", text: `A ${CALLOUTS[i % 3]} callout with **bold** text.` } : null,
    changes:
      i === 0
        ? []
        : [
            { op: "add", text: "Something added" },
            { op: "update", text: "Something updated" },
            { op: "remove", text: "Something removed" },
          ],
    code: lang ? { language: lang, source: CODE[lang], caption: `${lang} snippet` } : null,
    in_production: i === 2 ? ["A generic production note.", "A second paragraph of notes."] : [],
    metrics: { score: i === 0 ? null : 0.5 + i * 0.05, latency_ms: 800 + i * 150 },
    measurement: { variant: `sink_${i + 1}`, sample_size: 20 },
    trace_url: i === 1 ? "https://langfuse.example.com/project/sink/traces/2" : null,
    scene: snapshot({
      entities,
      links: linksFor(entities, i),
      flows: i >= 7 ? [] : FLOWS.filter((f) => f.path.every((id) => present.has(id))),
      groups: [],
    }),
    ...extra,
  });
}

const without = (ids: string[]) => new Set(ids);
const exits = without(["evaluator", "observability", "checkpointer", "dataset"]);

const steps: Step[] = [
  sinkStep(0, "problem", new Set()),
  sinkStep(1, "technique", new Set()),
  sinkStep(2, "technique", exits),
  sinkStep(3, "tradeoff", new Set()),
  sinkStep(4, "technique", new Set()),
  sinkStep(5, "technique", new Set()),
  sinkStep(6, "technique", new Set()),
  sinkStep(7, "recap", new Set()),
];

const withGroups = (s: Step, groups: Step["scene"]["groups"]): Step => ({ ...s, scene: { ...s.scene, groups } });
steps[1] = withGroups(steps[1] as Step, [
  box("front", "Front door", ["client", "human", "service"]),
  box("data", "Data", ["vector-db", "database"]),
]);
steps[2] = withGroups(steps[2] as Step, [box("front", "Front door, wider", ["client", "human", "service", "llm"])]);
steps[7] = withGroups(steps[7] as Step, [box("all-models", "Models", ["llm", "agent"])]);

export const kitchenSink: Lesson = {
  schema_version: 1,
  id: "kitchen-sink",
  title: "Kitchen sink",
  summary: "Every entity kind, status, badge tone, link style, flow kind, callout and code language, for design QA.",
  level: "beginner",
  minutes: 2,
  layout: { cols: COLS, rows: 4 },
  metrics: [
    {
      id: "score",
      label: "Score",
      description: "Illustrative score.",
      format: "percent",
      precision: 0,
      unit: null,
      better: "up",
    },
    {
      id: "latency_ms",
      label: "Latency",
      description: "Illustrative latency.",
      format: "duration_ms",
      precision: 0,
      unit: null,
      better: "down",
    },
  ],
  goals: [
    { text: "Every kind and status", step: "sink-1" },
    { text: "Groups and moves", step: "sink-2" },
    { text: "Exits", step: "sink-3" },
  ],
  steps,
  provenance: {
    placeholder: true,
    run_date: "2026-11-30",
    lab_commit: "0000000",
    models: [{ role: "generator", name: "example-chat-model" }],
    datasets: [
      { name: "None", url: "https://example.com", license: "CC0-1.0", subset: null, sample_size: null, revision: null },
    ],
    notes: "Design QA fixture.",
  },
};
