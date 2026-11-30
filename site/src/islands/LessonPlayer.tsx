import type { Lesson } from "@contract/lesson";
import { type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { NavEntry } from "../domain/catalog-nav";
import { chipModels } from "../domain/metrics";
import { keyToAction, type PlayerAction } from "../domain/player";
import { describeStatusChanges } from "../domain/scene-description";
import { diffScenes } from "../domain/scene-diff";
import { useMetricTween } from "../player/useMetricTween";
import { usePlayer } from "../player/usePlayer";
import { useReducedMotion } from "../player/useReducedMotion";
import { DiagramStage } from "./diagram/DiagramStage";
import { GoalsCard } from "./player/GoalsCard";
import { GuidePanel } from "./player/GuidePanel";
import { MetricHud } from "./player/MetricChip";
import { MobileStepBar } from "./player/MobileStepBar";
import { ShortcutsDialog } from "./player/ShortcutsDialog";
import { Stepper } from "./player/Stepper";

export interface LessonPlayerProps {
  readonly lesson: Lesson;
  readonly codeHtml: Readonly<Record<string, string>>;
  readonly pager: { readonly prev: NavEntry | null; readonly next: NavEntry | null };
  /** Static lesson header, passed from Astro so it sits in the main column. */
  readonly children?: ReactNode;
}

function isEditable(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

export default function LessonPlayer({ lesson, codeHtml, pager, children }: LessonPlayerProps) {
  const [state, rawDispatch] = usePlayer(lesson);
  const reducedMotion = useReducedMotion();
  const helpRef = useRef<HTMLDialogElement>(null);
  const railRef = useRef<HTMLElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const acted = useRef(false);
  const [announcement, setAnnouncement] = useState("");

  const dispatch = useCallback(
    (a: PlayerAction) => {
      acted.current = true;
      rawDispatch(a);
    },
    [rawDispatch],
  );
  const openHelp = useCallback(() => helpRef.current?.showModal(), []);

  const chips = useMemo(() => chipModels(lesson, state.index), [lesson, state.index]);
  const shown = useMetricTween(chips, state.runId, reducedMotion);
  const step = lesson.steps[state.index] ?? lesson.steps[0]!;

  useEffect(() => {
    if (!acted.current) return;
    const prev = lesson.steps[state.index - 1]?.scene ?? null;
    const changes = prev ? describeStatusChanges(diffScenes(prev, step.scene)) : "";
    setAnnouncement(`Step ${state.index + 1} of ${lesson.steps.length}: ${step.title}. ${changes}`.trim());
    if (railRef.current && railRef.current.scrollHeight > railRef.current.clientHeight) railRef.current.scrollTop = 0;
  }, [lesson.steps, state.index, step]);

  useEffect(() => {
    rootRef.current?.setAttribute("data-hydrated", "true");
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const active = document.activeElement;
      const stage = document.querySelector("[data-stage]");
      const action = keyToAction({
        key: e.key,
        altKey: e.altKey,
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        targetIsEditable: isEditable(e.target),
        focusOnStageOrBody: !active || active === document.body || (stage?.contains(active) ?? false),
        dialogOpen: document.querySelector("dialog[open]") !== null,
      });
      if (!action) return;
      if (action.type === "togglePause" && reducedMotion) return;
      e.preventDefault();
      if (action.type === "help") openHelp();
      else dispatch(action);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dispatch, openHelp, reducedMotion]);

  return (
    <div ref={rootRef} className="player" data-step={step.id}>
      <div className="player__main">
        {children}
        <MetricHud chips={chips} shown={shown} runId={state.runId} />
        <DiagramStage
          lesson={lesson}
          state={state}
          dispatch={dispatch}
          reducedMotion={reducedMotion}
          onHelp={openHelp}
        />
        <Stepper lesson={lesson} index={state.index} dispatch={dispatch} />
      </div>
      <aside ref={railRef} className="player__rail" aria-label="Step guide">
        <GuidePanel lesson={lesson} index={state.index} codeHtml={codeHtml} nextLesson={pager.next} />
        <GoalsCard lesson={lesson} index={state.index} dispatch={dispatch} />
      </aside>
      <MobileStepBar index={state.index} count={lesson.steps.length} dispatch={dispatch} />
      <ShortcutsDialog ref={helpRef} />
      <div className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>
    </div>
  );
}
