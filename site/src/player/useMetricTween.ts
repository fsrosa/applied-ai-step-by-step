import { useEffect, useRef, useState } from "react";
import { type ChipModel, formatMetricValue, tweenNumber } from "../domain/metrics";
import { TIMING } from "../domain/timing";

export interface ShownMetric {
  readonly display: string;
  /** True on the step where the value changed (drives the one-shot border flash). */
  readonly changed: boolean;
}

/**
 * Tweens chip values from what is on screen to the new step's values (contract §5.3).
 * Values without a number on either side, and reduced motion, swap instantly.
 */
export function useMetricTween(chips: readonly ChipModel[], runId: number, reducedMotion: boolean): ShownMetric[] {
  const shownRef = useRef<(number | null)[]>(chips.map((c) => c.value));
  const [tweening, setTweening] = useState<{ from: (number | null)[]; t: number } | null>(null);
  const [changed, setChanged] = useState<boolean[]>(() => chips.map(() => false));

  useEffect(() => {
    const from = shownRef.current;
    const to = chips.map((c) => c.value);
    const diff = to.map((v, i) => v !== (from[i] ?? null));
    setChanged(diff);
    if (reducedMotion || !diff.some(Boolean)) {
      shownRef.current = to;
      setTweening(null);
      return;
    }
    let raf = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / TIMING.METRIC_TWEEN_MS);
      shownRef.current = to.map((v, i) => {
        const f = from[i] ?? null;
        return v === null || f === null ? v : tweenNumber(f, v, t);
      });
      setTweening(t < 1 ? { from, t } : null);
      if (t < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      shownRef.current = to;
    };
    // runId re-triggers replays even when the step (and so `chips`) is unchanged.
  }, [chips, runId, reducedMotion]);

  return chips.map((c, i) => {
    const current = shownRef.current[i] ?? null;
    const display = tweening && current !== null && current !== c.value ? formatMetricValue(c.def, current) : c.display;
    return { display, changed: changed[i] ?? false };
  });
}
