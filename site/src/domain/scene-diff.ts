/** Snapshot diff between two scenes by id (contract §5.1). */
import type { Badge, Entity, Group, Link, Scene } from "@contract/lesson";

export type EntityChange = "position" | "label" | "sublabel" | "status" | "badges";
export type LinkChange = "style" | "label" | "arrow" | "endpoints";
export type GroupChange = "label" | "members";

export interface Updated<T, C> {
  readonly prev: T;
  readonly next: T;
  readonly changes: readonly C[];
}

export interface SceneDiff {
  readonly prev: Scene | null;
  readonly next: Scene;
  readonly entities: {
    readonly entered: readonly Entity[];
    readonly exited: readonly Entity[];
    readonly updated: readonly Updated<Entity, EntityChange>[];
    readonly unchanged: readonly Entity[];
  };
  readonly links: {
    readonly entered: readonly Link[];
    /** Links whose source or target exits: they leave in the exit phase with the entity. */
    readonly exitedWithEntity: readonly Link[];
    /** Remaining link exits, handled in the link phase. */
    readonly exited: readonly Link[];
    readonly updated: readonly Updated<Link, LinkChange>[];
    readonly unchanged: readonly Link[];
  };
  readonly groups: {
    readonly entered: readonly Group[];
    readonly exited: readonly Group[];
    readonly updated: readonly Updated<Group, GroupChange>[];
    readonly unchanged: readonly Group[];
  };
}

const sameBadges = (a: readonly Badge[], b: readonly Badge[]) =>
  a.length === b.length && a.every((x, i) => x.text === b[i]?.text && x.tone === b[i]?.tone);

function entityChanges(a: Entity, b: Entity): EntityChange[] {
  const out: EntityChange[] = [];
  if (a.col !== b.col || a.row !== b.row) out.push("position");
  if (a.label !== b.label) out.push("label");
  if (a.sublabel !== b.sublabel) out.push("sublabel");
  if (a.status !== b.status) out.push("status");
  if (!sameBadges(a.badges, b.badges)) out.push("badges");
  return out;
}

function linkChanges(a: Link, b: Link): LinkChange[] {
  const out: LinkChange[] = [];
  if (a.style !== b.style) out.push("style");
  if (a.label !== b.label) out.push("label");
  if (a.arrow !== b.arrow) out.push("arrow");
  if (a.source !== b.source || a.target !== b.target) out.push("endpoints");
  return out;
}

function groupChanges(a: Group, b: Group): GroupChange[] {
  const out: GroupChange[] = [];
  if (a.label !== b.label) out.push("label");
  if (a.members.length !== b.members.length || a.members.some((m, i) => m !== b.members[i])) out.push("members");
  return out;
}

function diffById<T extends { id: string }, C>(prev: readonly T[], next: readonly T[], changes: (a: T, b: T) => C[]) {
  const before = new Map(prev.map((x) => [x.id, x]));
  const after = new Set(next.map((x) => x.id));
  const entered: T[] = [];
  const updated: Updated<T, C>[] = [];
  const unchanged: T[] = [];
  for (const n of next) {
    const p = before.get(n.id);
    if (!p) entered.push(n);
    else {
      const c = changes(p, n);
      if (c.length > 0) updated.push({ prev: p, next: n, changes: c });
      else unchanged.push(n);
    }
  }
  const exited = prev.filter((p) => !after.has(p.id));
  return { entered, exited, updated, unchanged };
}

export function diffScenes(prev: Scene | null, next: Scene): SceneDiff {
  const entities = diffById(prev?.entities ?? [], next.entities, entityChanges);
  const links = diffById(prev?.links ?? [], next.links, linkChanges);
  const groups = diffById(prev?.groups ?? [], next.groups, groupChanges);
  const gone = new Set(entities.exited.map((e) => e.id));
  const withEntity = links.exited.filter((l) => gone.has(l.source) || gone.has(l.target));
  return {
    prev,
    next,
    entities,
    links: {
      entered: links.entered,
      exitedWithEntity: withEntity,
      exited: links.exited.filter((l) => !withEntity.includes(l)),
      updated: links.updated,
      unchanged: links.unchanged,
    },
    groups,
  };
}

export function isEmptyDiff(diff: SceneDiff): boolean {
  const { entities: e, links: l, groups: g } = diff;
  return (
    e.entered.length + e.exited.length + e.updated.length === 0 &&
    l.entered.length + l.exited.length + l.exitedWithEntity.length + l.updated.length === 0 &&
    g.entered.length + g.exited.length + g.updated.length === 0
  );
}
