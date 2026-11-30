/**
 * Preview-only fixture: exercises what the contract example does not (moves, exits with links,
 * broken links, error then fallback flows, equal-order fan-out, event flows, group member
 * changes, a step without measurements). Numbers are illustrative; provenance says so.
 */
import type { Lesson } from "@contract/lesson";
import { box, node, pill, snapshot, stepOf, token, wire } from "./author";

const client = node("client", "client", 0, 1, { label: "Client" });
const appAt2 = node("app", "service", 2, 1, { label: "App", sublabel: "FastAPI" });
const app = { ...appAt2, col: 1 };
const primaryAt4 = node("primary", "llm", 4, 1, { label: "Primary model", sublabel: "provider A" });
const primary = { ...primaryAt4, col: 5, row: 0 };
const backup = node("backup", "llm", 5, 2, { label: "Backup model", sublabel: "provider B" });
const gateway = node("gateway", "gateway", 3, 1, { label: "Gateway", sublabel: "LiteLLM" });
const traces = node("traces", "observability", 3, 0, { label: "Traces", sublabel: "Langfuse" });
const cache = node("cache", "cache", 3, 2, { label: "Response cache", sublabel: "exact match" });

const metrics = (availability: number | null, p95: number | null, cost: number | null, hit: number | null) => ({
  availability,
  latency_p95_ms: p95,
  cost_per_1k_usd: cost,
  cache_hit_rate: hit,
});

export const gatewayFallbackFixture: Lesson = {
  schema_version: 1,
  id: "fixture-gateway-fallback",
  title: "Gateway fallback (fixture)",
  summary: "A preview-only fixture that exercises moves, exits, broken links, fallback flows, fan-out and groups.",
  level: "advanced",
  minutes: 4,
  layout: { cols: 6, rows: 3 },
  metrics: [
    {
      id: "availability",
      label: "Availability",
      description: "Share of requests that received an answer.",
      format: "percent",
      precision: 1,
      unit: null,
      better: "up",
    },
    {
      id: "latency_p95_ms",
      label: "Latency p95",
      description: "95th percentile end-to-end latency.",
      format: "duration_ms",
      precision: 0,
      unit: null,
      better: "down",
    },
    {
      id: "cost_per_1k_usd",
      label: "Cost / 1k requests",
      description: "Model cost for 1,000 requests.",
      format: "usd",
      precision: 2,
      unit: null,
      better: "down",
    },
    {
      id: "cache_hit_rate",
      label: "Cache hits",
      description: "Share of requests served from the response cache.",
      format: "percent",
      precision: 0,
      unit: null,
      better: "up",
    },
  ],
  goals: [
    { text: "What a provider outage looks like", step: "outage" },
    { text: "Fallback through a gateway", step: "fallback" },
    { text: "Caching repeated questions", step: "cache" },
  ],
  steps: [
    stepOf({
      id: "single-provider",
      short: "One provider",
      chapter: "problem",
      title: "One provider, no plan B",
      body: ["The app calls a single model provider directly. Nothing is measured yet: this step sets the scene."],
      metrics: metrics(null, null, null, null),
      measurement: null,
      scene: snapshot({
        entities: [client, appAt2, { ...primaryAt4, status: "active" }],
        links: [wire("client", "app", { arrow: "both" }), wire("app", "primary", { arrow: "both" })],
        flows: [
          token("ask", ["client", "app"], 0, "request", { payload: "What is our refund policy?" }),
          token("call", ["app", "primary"], 1),
          token("answer", ["primary", "app", "client"], 2, "response"),
        ],
      }),
    }),
    stepOf({
      id: "outage",
      short: "Outage",
      chapter: "technique",
      title: "The provider goes down",
      body: ["Requests fail with `503` until the provider recovers. Availability drops to **96.0%** over the day."],
      callout: { kind: "warning", text: "A single provider is a single point of failure, however good its SLA." },
      changes: [{ op: "update", text: "Primary returns 503" }],
      metrics: metrics(0.96, 2400, 0.42, null),
      measurement: { variant: "direct_primary", sample_size: 50 },
      scene: snapshot({
        entities: [client, appAt2, { ...primaryAt4, status: "error", badges: [pill("503", "bad")] }],
        links: [wire("client", "app", { arrow: "both" }), wire("app", "primary", { style: "broken" })],
        flows: [
          token("ask", ["client", "app"], 0),
          token("call", ["app", "primary"], 1, "error", { label: "503 Service Unavailable" }),
        ],
      }),
    }),
    stepOf({
      id: "fallback",
      short: "Fallback",
      chapter: "technique",
      title: "Route through a gateway with a fallback",
      body: [
        "A gateway sits between the app and the models. When the primary fails, it retries on the backup and records the hop in a trace.",
        "Availability recovers to **99.8%**; the fallback hop costs latency on the requests that need it.",
      ],
      callout: { kind: "insight", text: "Fallback belongs in the gateway, not in every caller." },
      changes: [
        { op: "add", text: "Gateway with fallback" },
        { op: "add", text: "Backup model" },
      ],
      code: {
        language: "yaml",
        source:
          "model_list:\n  - model_name: chat\n    litellm_params: { model: provider-a/model }\n  - model_name: chat-backup\n    litellm_params: { model: provider-b/model }\nrouter_settings:\n  fallbacks: [{ chat: [chat-backup] }]",
        caption: "Gateway fallback configuration",
      },
      in_production: [
        "Fallbacks were configured per model family so a failure never silently switched to a much weaker model.",
      ],
      metrics: metrics(0.998, 3100, 0.47, null),
      measurement: { variant: "gateway_fallback", sample_size: 50 },
      trace_url: "https://langfuse.example.com/project/fixture/traces/fallback",
      scene: snapshot({
        entities: [
          client,
          { ...app, status: "active" },
          traces,
          { ...gateway, status: "active" },
          { ...primary, status: "error", badges: [pill("timeout", "bad")] },
          { ...backup, status: "active", badges: [pill("fallback", "info")] },
        ],
        links: [
          wire("client", "app", { arrow: "both" }),
          wire("app", "gateway", { arrow: "both" }),
          wire("gateway", "primary", { style: "broken" }),
          wire("gateway", "backup", { arrow: "both", label: "fallback" }),
          wire("gateway", "traces", { style: "dashed" }),
        ],
        flows: [
          token("ask", ["client", "app"], 0),
          token("route", ["app", "gateway"], 1),
          token("try-primary", ["gateway", "primary"], 2, "error", { label: "timeout after 10 s", duration_ms: 10000 }),
          token("try-backup", ["gateway", "backup"], 3, "request", { label: "fallback" }),
          token("answer", ["backup", "gateway", "app"], 4, "response"),
          token("trace", ["gateway", "traces"], 4, "event", { label: "span: fallback" }),
        ],
        groups: [box("pool", "Model pool", ["primary", "backup"])],
      }),
    }),
    stepOf({
      id: "cache",
      short: "Cache",
      chapter: "tradeoff",
      title: "Cache repeated questions",
      body: [
        "A third of questions repeat. An exact-match cache answers them without a model call; the primary is retired from the pool.",
      ],
      changes: [
        { op: "add", text: "Response cache" },
        { op: "remove", text: "Primary model" },
      ],
      metrics: metrics(0.998, 1900, 0.31, 0.33),
      measurement: { variant: "gateway_cache", sample_size: 50 },
      scene: snapshot({
        entities: [
          client,
          app,
          traces,
          { ...gateway, status: "active" },
          { ...backup, status: "active" },
          { ...cache, status: "active", badges: [pill("33% hit", "good")] },
        ],
        links: [
          wire("client", "app", { arrow: "both" }),
          wire("app", "gateway", { arrow: "both" }),
          wire("gateway", "backup", { arrow: "both" }),
          wire("gateway", "traces", { style: "dashed" }),
          wire("gateway", "cache", { arrow: "both", label: "lookup" }),
        ],
        flows: [
          token("ask", ["client", "app"], 0),
          token("route", ["app", "gateway"], 1),
          token("lookup", ["gateway", "cache"], 2, "request", { label: "exact match", duration_ms: 12 }),
          token("hit", ["cache", "gateway", "app"], 3, "response", { label: "cached answer" }),
          token("trace", ["gateway", "traces"], 3, "event"),
        ],
        groups: [box("pool", "Model pool", ["backup"])],
      }),
    }),
    stepOf({
      id: "recap",
      short: "Recap",
      chapter: "recap",
      title: "Recap: resilience as configuration",
      body: ["The gateway owns fallback, caching and tracing, so the app stays simple."],
      metrics: metrics(0.998, 1900, 0.31, 0.33),
      measurement: { variant: "gateway_cache", sample_size: 50 },
      scene: snapshot({
        entities: [client, app, traces, gateway, backup, cache],
        links: [
          wire("client", "app", { arrow: "both" }),
          wire("app", "gateway", { arrow: "both" }),
          wire("gateway", "backup", { arrow: "both" }),
          wire("gateway", "traces", { style: "dashed" }),
          wire("gateway", "cache", { arrow: "both" }),
        ],
      }),
    }),
  ],
  provenance: {
    placeholder: true,
    run_date: "2026-11-30",
    lab_commit: "0000000",
    models: [
      { role: "generator", name: "example-chat-model" },
      { role: "generator_alt", name: "example-backup-model" },
    ],
    datasets: [
      {
        name: "Example questions",
        url: "https://example.com/datasets/questions",
        license: "CC-BY-4.0",
        subset: null,
        sample_size: 50,
        revision: null,
      },
    ],
    notes: "Preview fixture for the site player. Numbers are illustrative.",
  },
};
