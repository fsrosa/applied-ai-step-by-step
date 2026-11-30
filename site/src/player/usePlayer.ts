import type { Lesson } from "@contract/lesson";
import { type Dispatch, useEffect, useLayoutEffect, useReducer, useRef } from "react";
import {
  initialPlayerState,
  playerReducer,
  resolveStepIndex,
  stepSearch,
  type PlayerAction,
  type PlayerState,
} from "../domain/player";

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

/**
 * Player state plus URL sync. The server renders step 0; a `?step=` deep link switches
 * instantly after hydration. Steps replace the history entry, so Back leaves the lesson.
 */
export function usePlayer(lesson: Lesson): [PlayerState, Dispatch<PlayerAction>] {
  const stepCount = lesson.steps.length;
  const [state, dispatch] = useReducer(
    (s: PlayerState, a: PlayerAction) => playerReducer(s, a, stepCount),
    undefined,
    () => initialPlayerState(0),
  );

  useIsoLayoutEffect(() => {
    const index = resolveStepIndex(lesson, window.location.search);
    if (index !== 0) {
      dispatch({ type: "go", index, source: "url" });
    } else if (new URLSearchParams(window.location.search).has("step")) {
      const url = `${window.location.pathname}${window.location.hash}`;
      window.history.replaceState(window.history.state, "", url);
    }
  }, [lesson]);

  const mounted = useRef(false);
  useEffect(() => {
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    const search = stepSearch(lesson, state.index);
    if (window.location.search === search) return;
    window.history.replaceState(
      window.history.state,
      "",
      `${window.location.pathname}${search}${window.location.hash}`,
    );
  }, [lesson, state.index]);

  return [state, dispatch];
}
