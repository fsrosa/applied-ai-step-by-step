import { useEffect, useRef, useState } from "react";

/** Longest frame step counted, so a throttled or resumed tab does not jump ahead. */
const MAX_FRAME_MS = 64;

/**
 * One `requestAnimationFrame` clock for the stage. Returns milliseconds elapsed since `runKey`
 * last changed, counting only time while `running`. Stops itself once `settleMs` is reached
 * (transition done and nothing loops).
 */
export function useStageClock(runKey: string | number, running: boolean, settleMs: number | null): number {
  const [elapsed, setElapsed] = useState(0);
  const elapsedRef = useRef(0);
  const [lastKey, setLastKey] = useState(runKey);

  if (lastKey !== runKey) {
    setLastKey(runKey);
    setElapsed(0);
  }

  useEffect(() => {
    elapsedRef.current = 0;
  }, [runKey]);

  useEffect(() => {
    if (!running) return;
    if (settleMs !== null && elapsedRef.current >= settleMs) return;
    let raf = 0;
    let last: number | null = null;
    const tick = (now: number) => {
      const dt = last === null ? 0 : Math.min(MAX_FRAME_MS, now - last);
      last = now;
      elapsedRef.current += dt;
      setElapsed(elapsedRef.current);
      if (settleMs !== null && elapsedRef.current >= settleMs) return;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [running, settleMs, runKey]);

  return elapsed;
}
