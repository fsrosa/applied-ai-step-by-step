/* Generated from contract/schema/lesson.schema.json by json-schema-to-typescript. Do not edit: run make contract-gen. */

export type Id = string;
export type Level = "beginner" | "intermediate" | "advanced";
export type Better = "up" | "down";
export type MetricFormat = "integer" | "decimal" | "percent" | "duration_ms" | "usd";
export type CalloutKind = "insight" | "tip" | "warning";
export type ChangeOp = "add" | "remove" | "update";
export type Chapter = "problem" | "technique" | "tradeoff" | "recap";
export type CodeLanguage = "python" | "typescript" | "json" | "yaml" | "bash" | "sql" | "text";
export type BadgeTone = "neutral" | "info" | "good" | "warning" | "bad";
export type EntityKind =
  | "client"
  | "human"
  | "service"
  | "llm"
  | "agent"
  | "tool"
  | "mcp_server"
  | "gateway"
  | "cache"
  | "guardrail"
  | "validator"
  | "retriever"
  | "search_index"
  | "vector_db"
  | "database"
  | "embedder"
  | "reranker"
  | "processor"
  | "ocr"
  | "document"
  | "dataset"
  | "evaluator"
  | "observability"
  | "checkpointer"
  | "queue"
  | "generic";
export type EntityStatus = "idle" | "active" | "warning" | "error" | "muted";
export type FlowKind = "request" | "response" | "error" | "event";
export type LinkArrow = "end" | "both" | "none";
export type LinkStyle = "solid" | "dashed" | "muted" | "broken";

export interface Lesson {
  /**
   * @minItems 1
   * @maxItems 6
   */
  goals: Goal[];
  id: Id;
  layout: Layout;
  level: Level;
  /**
   * @minItems 1
   * @maxItems 8
   */
  metrics: MetricDef[];
  minutes: number;
  provenance: Provenance;
  schema_version: 1;
  /**
   * @minItems 3
   * @maxItems 12
   */
  steps: Step[];
  summary: string;
  title: string;
}
export interface Goal {
  step: Id;
  text: string;
}
export interface Layout {
  cols: number;
  rows: number;
}
export interface MetricDef {
  better: Better;
  description: string;
  format: MetricFormat;
  id: Id;
  label: string;
  precision: number;
  unit: string | null;
}
export interface Provenance {
  /**
   * @minItems 1
   */
  datasets: DatasetRef[];
  lab_commit: string;
  /**
   * @minItems 1
   */
  models: ModelRef[];
  notes: string | null;
  placeholder: boolean;
  run_date: string;
}
export interface DatasetRef {
  license: string;
  name: string;
  /**
   * Pinned dataset revision (e.g. Hugging Face commit sha) the run used.
   */
  revision: string | null;
  sample_size: number | null;
  subset: string | null;
  url: string;
}
/**
 * A model used in the run: what it did (role) and which upstream model served it (name).
 */
export interface ModelRef {
  /**
   * Upstream model id resolved by the LiteLLM gateway (e.g. gpt-6-luna), not the gateway alias (e.g. chat-small), which is infra-internal and can be remapped.
   */
  name: string;
  /**
   * What the model did in the lesson, e.g. generator, judge, embedder, reranker. This is the role the lab maps to a gateway alias; the alias itself is not recorded.
   */
  role: string;
}
export interface Step {
  /**
   * @minItems 1
   * @maxItems 4
   */
  body: string[];
  callout: Callout | null;
  /**
   * @maxItems 6
   */
  changes: Change[];
  chapter: Chapter;
  code: CodeSnippet | null;
  id: Id;
  in_production: string[];
  measurement: Measurement | null;
  metrics: {
    [k: string]: number | null;
  };
  scene: Scene;
  short: string;
  title: string;
  trace_url: string | null;
}
export interface Callout {
  kind: CalloutKind;
  text: string;
}
export interface Change {
  op: ChangeOp;
  text: string;
}
export interface CodeSnippet {
  caption: string | null;
  language: CodeLanguage;
  source: string;
}
export interface Measurement {
  sample_size: number;
  variant: Id;
}
export interface Scene {
  entities: Entity[];
  flows: Flow[];
  groups: Group[];
  links: Link[];
}
export interface Entity {
  /**
   * @maxItems 3
   */
  badges: Badge[];
  col: number;
  id: Id;
  kind: EntityKind;
  label: string;
  row: number;
  status: EntityStatus;
  sublabel: string | null;
}
export interface Badge {
  text: string;
  tone: BadgeTone;
}
export interface Flow {
  duration_ms: number | null;
  id: Id;
  kind: FlowKind;
  label: string | null;
  order: number;
  /**
   * @minItems 2
   */
  path: Id[];
  payload: string | null;
}
export interface Group {
  id: Id;
  label: string;
  /**
   * @minItems 1
   */
  members: Id[];
}
export interface Link {
  arrow: LinkArrow;
  id: Id;
  label: string | null;
  source: Id;
  style: LinkStyle;
  target: Id;
}
