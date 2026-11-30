/**
 * Flow sequencing (contract §5.2): groups by `order` ascending, a group starts when the
 * slowest flow of the previous one has arrived, the whole sequence loops after a pause.
 */
import type { Entity, Flow, FlowKind, Scene } from "@contract/lesson";
import {
  angleOf,
  linkSegment,
  perpendicularOffset,
  pointAlong,
  segmentLength,
  type GridGeometry,
  type Point,
  type Segment,
} from "./geometry";
import type { Timing } from "./timing";

export interface ScheduledFlow {
  readonly flow: Flow;
  readonly groupIndex: number;
  readonly startMs: number;
  readonly hopMs: number;
  /** End of travel; the arrival marker plays from here for `ARRIVE_MS`. */
  readonly travelEndMs: number;
  readonly arriveEndMs: number;
}

export interface FlowGroup {
  readonly order: number;
  readonly startMs: number;
  readonly endMs: number;
  readonly flowIds: readonly string[];
}

export interface FlowSchedule {
  readonly flows: readonly ScheduledFlow[];
  readonly groups: readonly FlowGroup[];
  /** Loop length including the pause; 0 when the step has no flows (nothing loops). */
  readonly cycleMs: number;
}

export function hopDuration(flow: Flow, timing: Timing): number {
  if (flow.duration_ms === null) return timing.HOP_MS;
  const scaled = timing.HOP_MS * Math.sqrt(Math.max(0, flow.duration_ms) / timing.HOP_REF_MS);
  return Math.min(timing.HOP_MAX_MS, Math.max(timing.HOP_MIN_MS, scaled));
}

export function scheduleFlows(flows: readonly Flow[], timing: Timing): FlowSchedule {
  if (flows.length === 0) return { flows: [], groups: [], cycleMs: 0 };
  const orders = [...new Set(flows.map((f) => f.order))].sort((a, b) => a - b);
  const scheduled: ScheduledFlow[] = [];
  const groups: FlowGroup[] = [];
  let cursor = 0;
  orders.forEach((order, groupIndex) => {
    const members = flows.filter((f) => f.order === order);
    let groupEnd = cursor;
    for (const flow of members) {
      const hopMs = hopDuration(flow, timing);
      const travelEndMs = cursor + hopMs * (flow.path.length - 1);
      const arriveEndMs = travelEndMs + timing.ARRIVE_MS;
      scheduled.push({ flow, groupIndex, startMs: cursor, hopMs, travelEndMs, arriveEndMs });
      groupEnd = Math.max(groupEnd, arriveEndMs);
    }
    groups.push({ order, startMs: cursor, endMs: groupEnd, flowIds: members.map((f) => f.id) });
    cursor = groupEnd + timing.GROUP_GAP_MS;
  });
  const last = groups[groups.length - 1] as FlowGroup;
  return { flows: scheduled, groups, cycleMs: last.endMs + timing.LOOP_PAUSE_MS };
}

export type TokenPhase = "travel" | "arrive" | "fail";

export interface TokenFrame {
  readonly flowId: string;
  readonly kind: FlowKind;
  readonly point: Point;
  /** Tail start: a point behind the token along its hop. */
  readonly tail: Point;
  readonly angle: number;
  readonly phase: TokenPhase;
  /** 0..1 progress within the current phase (hop for travel, marker for arrive/fail). */
  readonly progress: number;
  readonly label: string | null;
  /** Entity the token is heading to or has reached. */
  readonly entityId: string;
}

const TAIL_UNITS = 18;
const OPPOSITE_OFFSET = 4;

/** Symmetric ease for token travel (`cubic-bezier(0.4, 0, 0.2, 1)` family). */
export function easeToken(p: number): number {
  return p < 0.5 ? 4 * p * p * p : 1 - (-2 * p + 2) ** 3 / 2;
}

/** Share of a hop at each end over which a token's label fades in or out. */
const LABEL_FADE = 0.3;

/** Label opacity for a travelling token: hidden at the components, full mid-hop. */
export function tokenLabelOpacity(progress: number): number {
  return Math.max(0, Math.min(1, progress / LABEL_FADE, (1 - progress) / LABEL_FADE));
}

export function cycleTime(schedule: FlowSchedule, tMs: number): number {
  if (schedule.cycleMs <= 0) return 0;
  return ((tMs % schedule.cycleMs) + schedule.cycleMs) % schedule.cycleMs;
}

export function sampleFlows(
  schedule: FlowSchedule,
  tMs: number,
  centres: ReadonlyMap<string, Point>,
  geo: GridGeometry,
): TokenFrame[] {
  if (schedule.cycleMs <= 0) return [];
  const t = cycleTime(schedule, tMs);
  const frames: { frame: TokenFrame; pair: string; forward: boolean; seg: Segment }[] = [];
  for (const s of schedule.flows) {
    if (t < s.startMs || t >= s.arriveEndMs) continue;
    const path = s.flow.path;
    if (t < s.travelEndMs) {
      const hop = Math.min(path.length - 2, Math.floor((t - s.startMs) / s.hopMs));
      const a = centres.get(path[hop] as string);
      const b = centres.get(path[hop + 1] as string);
      if (!a || !b) continue;
      const seg = linkSegment(geo, a, b);
      const p = (t - s.startMs - hop * s.hopMs) / s.hopMs;
      const f = easeToken(p);
      const len = segmentLength(seg);
      const tailF = len > 0 ? Math.max(0, f - TAIL_UNITS / len) : f;
      const from = path[hop] as string;
      const to = path[hop + 1] as string;
      frames.push({
        frame: {
          flowId: s.flow.id,
          kind: s.flow.kind,
          point: pointAlong(seg, f),
          tail: pointAlong(seg, tailF),
          angle: angleOf(seg),
          phase: "travel",
          progress: p,
          label: s.flow.label,
          entityId: to,
        },
        pair: from < to ? `${from}|${to}` : `${to}|${from}`,
        forward: from < to,
        seg,
      });
    } else {
      const a = centres.get(path[path.length - 2] as string);
      const b = centres.get(path[path.length - 1] as string);
      if (!a || !b) continue;
      const seg = linkSegment(geo, a, b);
      const to = path[path.length - 1] as string;
      frames.push({
        frame: {
          flowId: s.flow.id,
          kind: s.flow.kind,
          point: seg.to,
          tail: seg.to,
          angle: angleOf(seg),
          phase: s.flow.kind === "error" ? "fail" : "arrive",
          progress: (t - s.travelEndMs) / (s.arriveEndMs - s.travelEndMs),
          label: s.flow.label,
          entityId: to,
        },
        pair: "",
        forward: true,
        seg,
      });
    }
  }
  const directions = new Map<string, Set<boolean>>();
  for (const f of frames) {
    if (f.frame.phase !== "travel") continue;
    const set = directions.get(f.pair) ?? new Set<boolean>();
    set.add(f.forward);
    directions.set(f.pair, set);
  }
  return frames.map(({ frame, pair, seg }) => {
    if (frame.phase !== "travel" || (directions.get(pair)?.size ?? 0) < 2) return frame;
    const o = perpendicularOffset(seg, OPPOSITE_OFFSET);
    return {
      ...frame,
      point: { x: frame.point.x + o.x, y: frame.point.y + o.y },
      tail: { x: frame.tail.x + o.x, y: frame.tail.y + o.y },
    };
  });
}

/** Flows of the group playing at `tMs` (the Wire readout shows the first two). */
export function activeWire(schedule: FlowSchedule, tMs: number): Flow[] {
  if (schedule.cycleMs <= 0) return [];
  const t = cycleTime(schedule, tMs);
  const group = schedule.groups.find((g) => t >= g.startMs && t < g.endMs);
  if (!group) return [];
  return schedule.flows.filter((s) => group.flowIds.includes(s.flow.id)).map((s) => s.flow);
}

export interface SequenceItem {
  readonly id: string;
  readonly order: number;
  /** 1-based rank of the flow's order group (①, ②, …). */
  readonly ordinal: number;
  readonly pathLabels: readonly string[];
  readonly kind: FlowKind;
  readonly label: string | null;
  readonly payload: string | null;
  readonly durationMs: number | null;
}

export function sequenceItems(scene: Scene): SequenceItem[] {
  const labels = new Map(scene.entities.map((e: Entity) => [e.id, e.label]));
  const orders = [...new Set(scene.flows.map((f) => f.order))].sort((a, b) => a - b);
  return scene.flows
    .map((f, i) => ({ f, i }))
    .sort((a, b) => a.f.order - b.f.order || a.i - b.i)
    .map(({ f }) => ({
      id: f.id,
      order: f.order,
      ordinal: orders.indexOf(f.order) + 1,
      pathLabels: f.path.map((id) => labels.get(id) ?? id),
      kind: f.kind,
      label: f.label,
      payload: f.payload,
      durationMs: f.duration_ms,
    }));
}

export interface OrderMarker {
  readonly key: string;
  readonly point: Point;
  readonly angle: number;
  readonly ordinal: number;
  readonly kind: FlowKind;
}

/** Reduced-motion stand-in for tokens: numbered markers on every hop, spread along shared links. */
export function orderMarkers(scene: Scene, centres: ReadonlyMap<string, Point>, geo: GridGeometry): OrderMarker[] {
  const items = sequenceItems(scene);
  const byFlow = new Map(scene.flows.map((f) => [f.id, f]));
  const hops: { key: string; pair: string; reversed: boolean; a: Point; b: Point; ordinal: number; kind: FlowKind }[] =
    [];
  for (const item of items) {
    const f = byFlow.get(item.id) as Flow;
    for (let h = 0; h < f.path.length - 1; h++) {
      const from = f.path[h] as string;
      const to = f.path[h + 1] as string;
      const a = centres.get(from);
      const b = centres.get(to);
      if (!a || !b) continue;
      hops.push({
        key: `${f.id}:${h}`,
        pair: from < to ? `${from}|${to}` : `${to}|${from}`,
        reversed: from > to,
        a,
        b,
        ordinal: item.ordinal,
        kind: f.kind,
      });
    }
  }
  const perPair = new Map<string, number>();
  for (const h of hops) perPair.set(h.pair, (perPair.get(h.pair) ?? 0) + 1);
  const seen = new Map<string, number>();
  return hops.map((h) => {
    const n = perPair.get(h.pair) ?? 1;
    const k = seen.get(h.pair) ?? 0;
    seen.set(h.pair, k + 1);
    const seg = linkSegment(geo, h.a, h.b);
    const fraction = (k + 1) / (n + 1);
    const along = h.reversed ? 1 - fraction : fraction;
    return { key: h.key, point: pointAlong(seg, along), angle: angleOf(seg), ordinal: h.ordinal, kind: h.kind };
  });
}
