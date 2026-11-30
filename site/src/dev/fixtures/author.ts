/** Tiny typed constructors for preview fixtures (mirrors `lesson_contract.authoring`). */
import type { Badge, Entity, EntityKind, Flow, FlowKind, Group, Link, Scene, Step } from "@contract/lesson";

export const node = (id: string, kind: EntityKind, col: number, row: number, extra: Partial<Entity> = {}): Entity => ({
  id,
  kind,
  label: id,
  sublabel: null,
  col,
  row,
  status: "idle",
  badges: [],
  ...extra,
});

export const wire = (source: string, target: string, extra: Partial<Link> = {}): Link => ({
  id: `${source}-${target}`,
  source,
  target,
  label: null,
  style: "solid",
  arrow: "end",
  ...extra,
});

export const token = (
  id: string,
  path: string[],
  order: number,
  kind: FlowKind = "request",
  extra: Partial<Flow> = {},
): Flow => ({
  id,
  path,
  kind,
  order,
  label: null,
  payload: null,
  duration_ms: null,
  ...extra,
});

export const pill = (text: string, tone: Badge["tone"]): Badge => ({ text, tone });

export const box = (id: string, label: string, members: string[]): Group => ({ id, label, members });

export const snapshot = (parts: Partial<Scene>): Scene => ({
  entities: [],
  links: [],
  flows: [],
  groups: [],
  ...parts,
});

export const stepOf = (
  base: Omit<Step, "callout" | "changes" | "code" | "in_production" | "trace_url"> & Partial<Step>,
): Step => ({
  callout: null,
  changes: [],
  code: null,
  in_production: [],
  trace_url: null,
  ...base,
});
