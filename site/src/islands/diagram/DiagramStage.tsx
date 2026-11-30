import type { Flow, FlowKind, Lesson } from "@contract/lesson";
import { useEffect, useId, useMemo, useRef, useState, type TouchEvent } from "react";
import {
  activeWire,
  cycleTime,
  orderMarkers,
  sampleFlows,
  scheduleFlows,
  sequenceItems,
  type FlowSchedule,
} from "../../domain/flow-schedule";
import { gridGeometry } from "../../domain/geometry";
import { swipeToAction, type PlayerAction, type PlayerState } from "../../domain/player";
import { describeScene } from "../../domain/scene-description";
import { focusX, scrollLeftFor } from "../../domain/stage-focus";
import { diffScenes } from "../../domain/scene-diff";
import { TIMING } from "../../domain/timing";
import { finalCentres, planTransition, sampleTransition } from "../../domain/transition-plan";
import { useInView, usePageVisible } from "../../player/useInView";
import { useStageClock } from "../../player/useStageClock";
import { UiIcon } from "../UiIcon";
import { FlowLegend } from "./FlowLegend";
import { SequenceList } from "./SequenceList";
import { StageCanvas } from "./StageCanvas";
import { StageToolbar } from "./StageToolbar";
import { WireReadout } from "./WireReadout";

const KIND_ORDER: readonly FlowKind[] = ["request", "response", "event", "error"];

/** Flows of the group that played most recently, so the Wire readout holds between groups. */
function lastPlayedGroup(schedule: FlowSchedule, tMs: number): Flow[] {
  if (schedule.groups.length === 0) return [];
  const t = cycleTime(schedule, tMs);
  const group = [...schedule.groups].reverse().find((g) => g.startMs <= t) ?? schedule.groups[0]!;
  return schedule.flows.filter((s) => group.flowIds.includes(s.flow.id)).map((s) => s.flow);
}
const cleanId = (id: string) => id.replace(/[^a-zA-Z0-9_-]/g, "");

export interface DiagramStageProps {
  readonly lesson: Lesson;
  readonly state: PlayerState;
  readonly dispatch: (action: PlayerAction) => void;
  readonly reducedMotion: boolean;
  readonly onHelp: () => void;
}

export function DiagramStage({ lesson, state, dispatch, reducedMotion, onHelp }: DiagramStageProps) {
  const uid = cleanId(useId());
  const figureRef = useRef<HTMLElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [textView, setTextView] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const inView = useInView(figureRef);
  const pageVisible = usePageVisible();

  const geo = useMemo(() => gridGeometry(lesson.layout), [lesson.layout]);
  const step = lesson.steps[state.index] ?? lesson.steps[0]!;
  const scene = step.scene;
  const fromScene = state.from !== null ? (lesson.steps[state.from]?.scene ?? null) : null;
  const instant = state.instant || reducedMotion;

  const plan = useMemo(
    () => planTransition(diffScenes(instant ? null : fromScene, scene), geo, TIMING, { instant }),
    // runId restarts the plan on replay even when the scenes are the same objects.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [fromScene, scene, geo, instant, state.runId],
  );
  const schedule = useMemo(() => scheduleFlows(scene.flows, TIMING), [scene]);
  const centres = useMemo(() => finalCentres(plan), [plan]);
  const newIds = useMemo(() => {
    const prev = lesson.steps[state.index - 1]?.scene;
    return new Set(prev ? diffScenes(prev, scene).entities.entered.map((e) => e.id) : []);
  }, [lesson.steps, state.index, scene]);
  const description = useMemo(() => describeScene(scene), [scene]);
  const items = useMemo(() => sequenceItems(scene), [scene]);
  const kinds = useMemo(() => KIND_ORDER.filter((k) => scene.flows.some((f) => f.kind === k)), [scene]);

  useEffect(() => {
    const el = scrollRef.current;
    const svg = el?.querySelector("svg");
    if (!el || !svg || el.scrollWidth <= el.clientWidth + 1) return;
    const left = scrollLeftFor(focusX(scene, newIds, geo), geo, svg.clientWidth, el.clientWidth);
    el.scrollTo({ left, behavior: instant ? "auto" : "smooth" });
  }, [scene, newIds, geo, instant, state.runId]);

  const running = !state.paused && !reducedMotion && inView && pageVisible;
  const settleMs = schedule.cycleMs > 0 ? null : plan.totalMs;
  const elapsed = useStageClock(state.runId, running, settleMs);

  const frame = sampleTransition(plan, state.paused ? Infinity : elapsed);
  const flowT = elapsed - plan.flowsStartMs;
  const tokens = reducedMotion || flowT < 0 ? [] : sampleFlows(schedule, flowT, centres, geo);
  const showMarkers = reducedMotion || (state.paused && tokens.length === 0);
  const markers = useMemo(
    () => (showMarkers ? orderMarkers(scene, centres, geo) : []),
    [showMarkers, scene, centres, geo],
  );
  const hitIds = new Set(tokens.filter((t) => t.phase === "fail").map((t) => t.entityId));
  const wire = reducedMotion || flowT < 0 ? [] : activeWire(schedule, flowT);
  const heldWire = wire.length > 0 ? wire : lastPlayedGroup(schedule, Math.max(0, flowT));

  const title = `Diagram, step ${state.index + 1}: ${step.title}`;
  const canvas = (prefix: string, className?: string) => (
    <StageCanvas
      idPrefix={prefix}
      geo={geo}
      frame={frame}
      tokens={tokens}
      markers={markers}
      newIds={newIds}
      hitIds={hitIds}
      title={title}
      description={description}
      {...(className ? { className } : {})}
    />
  );

  const touch = useRef<{ x: number; y: number; scroll: number } | null>(null);
  const onTouchStart = (e: TouchEvent) => {
    const t = e.touches[0];
    if (!t || e.touches.length > 1) return;
    touch.current = { x: t.clientX, y: t.clientY, scroll: scrollRef.current?.scrollLeft ?? 0 };
  };
  const onTouchEnd = (e: TouchEvent) => {
    const start = touch.current;
    touch.current = null;
    const t = e.changedTouches[0];
    if (!start || !t) return;
    if (Math.abs((scrollRef.current?.scrollLeft ?? 0) - start.scroll) > 2) return;
    const action = swipeToAction(t.clientX - start.x, t.clientY - start.y);
    if (action) dispatch(action);
  };

  const openExpand = () => {
    setExpanded(true);
    dialogRef.current?.showModal();
  };
  const textViewId = `${uid}-text`;
  const playing = tokens.length > 0 || wire.length > 0;

  return (
    <figure
      ref={figureRef}
      className={`stage${state.paused ? " is-paused" : ""}${reducedMotion ? " is-static" : ""}`}
      aria-label="Architecture diagram"
      data-stage=""
      tabIndex={-1}
    >
      <div className="stage__head">
        <FlowLegend kinds={kinds} />
        <StageToolbar
          paused={state.paused}
          reducedMotion={reducedMotion}
          textView={textView}
          textViewId={textViewId}
          onReplay={() => dispatch({ type: "replay" })}
          onTogglePause={() => dispatch({ type: "togglePause" })}
          onToggleText={() => setTextView((v) => !v)}
          onExpand={openExpand}
          onHelp={onHelp}
        />
      </div>
      {/* The stage scrolls sideways on narrow screens, so it must be reachable by keyboard (WCAG 2.1.1). */}
      <div
        ref={scrollRef}
        className="stage__scroll"
        // eslint-disable-next-line jsx-a11y-x/no-noninteractive-tabindex
        tabIndex={0}
        style={{ ["--stage-min-w" as string]: `${Math.round(geo.width * 0.54)}px` }}
        onTouchStart={onTouchStart}
        onTouchEnd={onTouchEnd}
      >
        {canvas(`${uid}-stage`)}
      </div>
      <figcaption className="stage__foot">
        {reducedMotion || items.length === 0 ? (
          <span className="stage__note">
            {items.length === 0
              ? "No messages travel in this step."
              : "Animation is off: numbered markers show the order of messages."}
          </span>
        ) : (
          <WireReadout flows={heldWire} idle={!playing} />
        )}
        {state.paused && !reducedMotion && <span className="stage__paused">Paused</span>}
      </figcaption>
      <div id={textViewId} className="stage__text" hidden={!textView && !reducedMotion}>
        {textView && <p className="stage__desc">{description}</p>}
        <h3 className="eyebrow">Sequence</h3>
        <SequenceList items={items} />
      </div>
      <dialog ref={dialogRef} className="stage-dialog" aria-label="Expanded diagram" onClose={() => setExpanded(false)}>
        <div className="stage-dialog__bar">
          <span className="stage-dialog__title">
            <span className="eyebrow">
              Step {state.index + 1} / {lesson.steps.length}
            </span>{" "}
            {step.title}
          </span>
          <button type="button" className="tool tool--icon" onClick={() => dialogRef.current?.close()}>
            <UiIcon name="close" />
            <span className="visually-hidden">Close expanded diagram</span>
          </button>
        </div>
        {expanded && <div className="stage-dialog__canvas">{canvas(`${uid}-big`)}</div>}
      </dialog>
    </figure>
  );
}
