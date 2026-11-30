/**
 * Phased transition between two snapshots (contract §5.1, design.md §6):
 * exits → updates/moves → enters → link changes → flows. Empty phases collapse to 0 ms.
 * `sampleTransition` is pure: any time `t` maps to one frame, so tests can assert frames.
 */
import type { Entity, Group, Link } from "@contract/lesson";
import { cellCenter, groupRect, linkSegment, type GridGeometry, type Point, type Rect } from "./geometry";
import type { SceneDiff } from "./scene-diff";
import type { Timing } from "./timing";

export interface PhaseWindow {
  readonly start: number;
  readonly duration: number;
}

export interface TransitionPlan {
  readonly diff: SceneDiff;
  readonly geo: GridGeometry;
  readonly instant: boolean;
  readonly phases: {
    readonly exit: PhaseWindow;
    readonly update: PhaseWindow;
    readonly enter: PhaseWindow;
    readonly link: PhaseWindow;
  };
  /** Per entering entity: delay after the enter phase starts (reading order stagger). */
  readonly enterDelays: ReadonlyMap<string, number>;
  readonly enterMs: number;
  readonly totalMs: number;
  readonly flowsStartMs: number;
}

export interface EntityFrame {
  readonly id: string;
  readonly center: Point;
  readonly opacity: number;
  readonly scale: number;
  readonly data: Entity;
  readonly isNew: boolean;
  readonly exiting: boolean;
}

export interface LinkFrame {
  readonly id: string;
  readonly from: Point;
  readonly to: Point;
  readonly opacity: number;
  /** Portion of the line drawn from source to target, 0..1. */
  readonly drawn: number;
  readonly data: Link;
}

export interface GroupFrame {
  readonly id: string;
  readonly rect: Rect;
  readonly opacity: number;
  readonly data: Group;
}

export interface SceneFrame {
  readonly entities: readonly EntityFrame[];
  readonly links: readonly LinkFrame[];
  readonly groups: readonly GroupFrame[];
}

const window = (start: number, duration: number): PhaseWindow => ({ start, duration });
const end = (w: PhaseWindow) => w.start + w.duration;

export function planTransition(
  diff: SceneDiff,
  geo: GridGeometry,
  timing: Timing,
  opts: { instant: boolean },
): TransitionPlan {
  const { entities: e, links: l, groups: g } = diff;
  const entering = [...e.entered].sort((a, b) => a.row - b.row || a.col - b.col);
  const enterDelays = new Map<string, number>();
  entering.forEach((x, i) => {
    enterDelays.set(x.id, opts.instant ? 0 : Math.min(i * timing.ENTER_STAGGER_MS, timing.ENTER_STAGGER_CAP_MS));
  });

  if (opts.instant) {
    const zero = window(0, 0);
    return {
      diff,
      geo,
      instant: true,
      phases: { exit: zero, update: zero, enter: zero, link: zero },
      enterDelays,
      enterMs: 0,
      totalMs: 0,
      flowsStartMs: timing.FIRST_FLOW_DELAY_MS,
    };
  }

  const hasExit = e.exited.length + l.exitedWithEntity.length + g.exited.length > 0;
  const exit = window(0, hasExit ? timing.EXIT_MS : 0);
  const hasUpdate = e.updated.length + g.updated.length > 0;
  const update = window(end(exit), hasUpdate ? timing.UPDATE_MS : 0);
  const stagger = Math.min(Math.max(0, entering.length - 1) * timing.ENTER_STAGGER_MS, timing.ENTER_STAGGER_CAP_MS);
  const hasEnter = e.entered.length + g.entered.length > 0;
  const enter = window(end(update), hasEnter ? timing.ENTER_MS + stagger : 0);
  const hasLink = l.entered.length + l.exited.length + l.updated.length > 0;
  const link = window(end(enter), hasLink ? timing.LINK_MS : 0);
  const totalMs = end(link);
  return {
    diff,
    geo,
    instant: false,
    phases: { exit, update, enter, link },
    enterDelays,
    enterMs: timing.ENTER_MS,
    totalMs,
    flowsStartMs: totalMs,
  };
}

function progress(t: number, start: number, duration: number): number {
  if (duration <= 0) return t >= start ? 1 : 0;
  return Math.min(1, Math.max(0, (t - start) / duration));
}

/** Decelerating ease (approximates `cubic-bezier(0.2, 0, 0, 1)`). */
export function easeStandard(p: number): number {
  return 1 - (1 - p) ** 3;
}

const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const lerpPoint = (a: Point, b: Point, k: number): Point => ({ x: lerp(a.x, b.x, k), y: lerp(a.y, b.y, k) });
const lerpRect = (a: Rect, b: Rect, k: number): Rect => ({
  x: lerp(a.x, b.x, k),
  y: lerp(a.y, b.y, k),
  w: lerp(a.w, b.w, k),
  h: lerp(a.h, b.h, k),
});

function membersRect(geo: GridGeometry, group: Group, entities: readonly Entity[]): Rect {
  const cells = group.members.flatMap((id) => {
    const found = entities.find((x) => x.id === id);
    return found ? [{ col: found.col, row: found.row }] : [];
  });
  return groupRect(geo, cells);
}

export function sampleTransition(plan: TransitionPlan, tMs: number): SceneFrame {
  const { diff, geo, phases } = plan;
  const t = plan.instant ? Infinity : tMs;
  const centre = (x: Entity) => cellCenter(geo, x.col, x.row);

  const exitP = easeStandard(progress(t, phases.exit.start, phases.exit.duration));
  const updateP = easeStandard(progress(t, phases.update.start, phases.update.duration));
  const linkP = easeStandard(progress(t, phases.link.start, phases.link.duration));
  const exitDone = t >= end(phases.exit);

  const entities: EntityFrame[] = [];
  if (!exitDone) {
    for (const x of diff.entities.exited) {
      const c = centre(x);
      entities.push({
        id: x.id,
        center: { x: c.x, y: c.y + 2 * exitP },
        opacity: 1 - exitP,
        scale: 1,
        data: x,
        isNew: false,
        exiting: true,
      });
    }
  }
  for (const u of diff.entities.updated) {
    entities.push({
      id: u.next.id,
      center: lerpPoint(centre(u.prev), centre(u.next), updateP),
      opacity: 1,
      scale: 1,
      data: exitDone ? u.next : u.prev,
      isNew: false,
      exiting: false,
    });
  }
  for (const x of diff.entities.unchanged) {
    entities.push({ id: x.id, center: centre(x), opacity: 1, scale: 1, data: x, isNew: false, exiting: false });
  }
  for (const x of diff.entities.entered) {
    const delay = plan.enterDelays.get(x.id) ?? 0;
    const p = easeStandard(progress(t, phases.enter.start + delay, plan.instant ? 0 : plan.enterMs));
    entities.push({
      id: x.id,
      center: centre(x),
      opacity: p,
      scale: 0.96 + 0.04 * p,
      data: x,
      isNew: diff.prev !== null,
      exiting: false,
    });
  }
  const order = new Map(diff.next.entities.map((x, i) => [x.id, i]));
  entities.sort((a, b) => (order.get(a.id) ?? -1) - (order.get(b.id) ?? -1));

  const centres = new Map(entities.map((x) => [x.id, x.center]));
  const seg = (l: Link) => {
    const a = centres.get(l.source);
    const b = centres.get(l.target);
    return a && b ? linkSegment(geo, a, b) : null;
  };
  const links: LinkFrame[] = [];
  const pushLink = (l: Link, opacity: number, drawn: number) => {
    const s = seg(l);
    if (s) links.push({ id: l.id, from: s.from, to: s.to, opacity, drawn, data: l });
  };
  if (!exitDone) for (const l of diff.links.exitedWithEntity) pushLink(l, 1 - exitP, 1);
  if (t < end(phases.link)) for (const l of diff.links.exited) pushLink(l, 1 - linkP, 1);
  for (const l of diff.links.unchanged) pushLink(l, 1, 1);
  for (const u of diff.links.updated) {
    const started = t >= phases.link.start;
    const redraw = u.changes.includes("endpoints");
    pushLink(started ? u.next : u.prev, 1, redraw && started ? linkP : 1);
  }
  for (const l of diff.links.entered) pushLink(l, linkP > 0 ? 1 : 0, linkP);

  const groups: GroupFrame[] = [];
  const prevEntities = diff.prev?.entities ?? [];
  if (!exitDone) {
    for (const g of diff.groups.exited) {
      groups.push({ id: g.id, rect: membersRect(geo, g, prevEntities), opacity: 1 - exitP, data: g });
    }
  }
  for (const u of diff.groups.updated) {
    const from = membersRect(geo, u.prev, prevEntities);
    const to = membersRect(geo, u.next, diff.next.entities);
    groups.push({ id: u.next.id, rect: lerpRect(from, to, updateP), opacity: 1, data: exitDone ? u.next : u.prev });
  }
  for (const g of diff.groups.unchanged) {
    const to = membersRect(geo, g, diff.next.entities);
    const from = diff.prev ? membersRect(geo, g, prevEntities) : to;
    groups.push({ id: g.id, rect: lerpRect(from, to, updateP), opacity: 1, data: g });
  }
  for (const g of diff.groups.entered) {
    const p = easeStandard(progress(t, phases.enter.start, plan.instant ? 0 : plan.enterMs));
    groups.push({ id: g.id, rect: membersRect(geo, g, diff.next.entities), opacity: p, data: g });
  }

  return { entities, links, groups };
}

/** Final entity centres of the target scene (flows run on these). */
export function finalCentres(plan: TransitionPlan): Map<string, Point> {
  return new Map(plan.diff.next.entities.map((x) => [x.id, cellCenter(plan.geo, x.col, x.row)]));
}
