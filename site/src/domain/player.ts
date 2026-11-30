/** Player state machine, URL mapping and input mapping (site spec §2 item 8). */
import type { Lesson } from "@contract/lesson";

export interface PlayerState {
  readonly index: number;
  /** Step the transition starts from; `null` renders the snapshot directly. */
  readonly from: number | null;
  readonly instant: boolean;
  /** Bumped on every transition so the stage restarts its clock. */
  readonly runId: number;
  readonly paused: boolean;
}

export type GoSource = "url" | "init" | "user";

export type PlayerAction =
  | { readonly type: "go"; readonly index: number; readonly source: GoSource }
  | { readonly type: "next" }
  | { readonly type: "prev" }
  | { readonly type: "first" }
  | { readonly type: "last" }
  | { readonly type: "togglePause" }
  | { readonly type: "replay" };

export type InputAction = PlayerAction | { readonly type: "help" };

export function initialPlayerState(index = 0): PlayerState {
  return { index, from: null, instant: true, runId: 0, paused: false };
}

function goTo(state: PlayerState, index: number, stepCount: number, source: GoSource): PlayerState {
  if (!Number.isInteger(index) || index < 0 || index >= stepCount) return state;
  if (source !== "user") return { ...state, index, from: null, instant: true, runId: state.runId + 1 };
  if (index === state.index) return state;
  const adjacent = Math.abs(index - state.index) === 1;
  return {
    ...state,
    index,
    from: adjacent ? state.index : null,
    instant: !adjacent,
    runId: state.runId + 1,
  };
}

/** `stepCount` is bound by the caller: `(s, a) => playerReducer(s, a, lesson.steps.length)`. */
export function playerReducer(state: PlayerState, action: PlayerAction, stepCount: number): PlayerState {
  switch (action.type) {
    case "go":
      return goTo(state, action.index, stepCount, action.source);
    case "next":
      return goTo(state, state.index + 1, stepCount, "user");
    case "prev":
      return goTo(state, state.index - 1, stepCount, "user");
    case "first":
      return goTo(state, 0, stepCount, "user");
    case "last":
      return goTo(state, stepCount - 1, stepCount, "user");
    case "togglePause":
      return { ...state, paused: !state.paused };
    case "replay":
      return {
        ...state,
        from: state.index > 0 ? state.index - 1 : null,
        instant: state.index === 0,
        runId: state.runId + 1,
      };
  }
}

export function resolveStepIndex(lesson: Lesson, search: string): number {
  const id = new URLSearchParams(search).get("step");
  if (!id) return 0;
  const i = lesson.steps.findIndex((s) => s.id === id);
  return i === -1 ? 0 : i;
}

export function stepSearch(lesson: Lesson, index: number): string {
  if (index <= 0) return "";
  const step = lesson.steps[index];
  return step ? `?step=${encodeURIComponent(step.id)}` : "";
}

export interface KeyInput {
  readonly key: string;
  readonly altKey: boolean;
  readonly ctrlKey: boolean;
  readonly metaKey: boolean;
  readonly targetIsEditable: boolean;
  readonly focusOnStageOrBody: boolean;
  readonly dialogOpen: boolean;
}

export function keyToAction(input: KeyInput): InputAction | null {
  if (input.altKey || input.ctrlKey || input.metaKey || input.targetIsEditable || input.dialogOpen) return null;
  switch (input.key) {
    case "ArrowRight":
      return { type: "next" };
    case "ArrowLeft":
      return { type: "prev" };
    case "Home":
      return { type: "first" };
    case "End":
      return { type: "last" };
    case "r":
    case "R":
      return { type: "replay" };
    case "p":
    case "P":
      return { type: "togglePause" };
    case " ":
      return input.focusOnStageOrBody ? { type: "togglePause" } : null;
    case "?":
      return { type: "help" };
    default:
      return null;
  }
}

export const SWIPE_MIN_PX = 48;

export function swipeToAction(dx: number, dy: number): PlayerAction | null {
  if (Math.abs(dx) < SWIPE_MIN_PX || Math.abs(dx) <= 2 * Math.abs(dy)) return null;
  return dx < 0 ? { type: "next" } : { type: "prev" };
}

export function goalsReached(lesson: Lesson, index: number): boolean[] {
  return lesson.goals.map((g) => {
    const at = lesson.steps.findIndex((s) => s.id === g.step);
    return at !== -1 && index >= at;
  });
}

export const CHAPTER_LABEL: Record<Lesson["steps"][number]["chapter"], string> = {
  problem: "Problem",
  technique: "Technique",
  tradeoff: "Trade-off",
  recap: "Recap",
};

export interface ChapterSegment {
  readonly chapter: Lesson["steps"][number]["chapter"];
  readonly label: string;
  readonly start: number;
  readonly end: number;
}

/** Contiguous chapter runs for the ruler stepper. */
export function chapterSegments(lesson: Lesson): ChapterSegment[] {
  const out: ChapterSegment[] = [];
  lesson.steps.forEach((s, i) => {
    const last = out[out.length - 1];
    if (last && last.chapter === s.chapter) out[out.length - 1] = { ...last, end: i };
    else out.push({ chapter: s.chapter, label: CHAPTER_LABEL[s.chapter], start: i, end: i });
  });
  return out;
}
