/**
 * Site-authored illustration for the home page when no lesson is routable yet (production
 * before the first lesson ships). It carries no metrics, so it makes no measured claims.
 */
import type { Entity, Layout, Link, Scene } from "@contract/lesson";

const node = (
  id: string,
  kind: Entity["kind"],
  label: string,
  sublabel: string | null,
  col: number,
  row: number,
  status: Entity["status"] = "idle",
): Entity => ({
  id,
  kind,
  label,
  sublabel,
  col,
  row,
  status,
  badges: [],
});

const wire = (
  id: string,
  source: string,
  target: string,
  arrow: Link["arrow"],
  style: Link["style"] = "solid",
  label: string | null = null,
): Link => ({
  id,
  source,
  target,
  arrow,
  style,
  label,
});

export const heroLayout: Layout = { cols: 4, rows: 2 };

export const heroScene: Scene = {
  entities: [
    node("app", "client", "Your app", "FastAPI", 0, 0),
    node("gateway", "gateway", "LiteLLM", "gateway", 1, 0, "active"),
    node("model", "llm", "Model", "any provider", 2, 0),
    node("schema", "validator", "Schema check", "Pydantic", 3, 0),
    node("cache", "cache", "Cache", "semantic", 1, 1),
    node("traces", "observability", "Langfuse", "traces", 2, 1),
    node("evals", "evaluator", "Evals", "LLM judge", 3, 1),
  ],
  links: [
    wire("app-gateway", "app", "gateway", "both"),
    wire("gateway-model", "gateway", "model", "both"),
    wire("model-schema", "model", "schema", "end"),
    wire("gateway-cache", "gateway", "cache", "both", "dashed"),
    wire("gateway-traces", "gateway", "traces", "end", "dashed"),
    wire("traces-evals", "traces", "evals", "end"),
  ],
  flows: [
    {
      id: "ask",
      kind: "request",
      path: ["app", "gateway", "model"],
      order: 1,
      label: null,
      payload: null,
      duration_ms: null,
    },
    {
      id: "answer",
      kind: "response",
      path: ["model", "schema"],
      order: 2,
      label: null,
      payload: null,
      duration_ms: null,
    },
    {
      id: "trace",
      kind: "event",
      path: ["gateway", "traces"],
      order: 2,
      label: null,
      payload: null,
      duration_ms: null,
    },
    { id: "score", kind: "event", path: ["traces", "evals"], order: 3, label: null, payload: null, duration_ms: null },
  ],
  groups: [],
};
