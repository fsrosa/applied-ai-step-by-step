/** Animation timing (design.md §6). Every deriver and hook reads times from here. */
export const TIMING = {
  EXIT_MS: 200,
  UPDATE_MS: 360,
  ENTER_MS: 280,
  ENTER_STAGGER_MS: 50,
  ENTER_STAGGER_CAP_MS: 300,
  LINK_MS: 280,
  HOP_MS: 700,
  HOP_MIN_MS: 350,
  HOP_MAX_MS: 2200,
  HOP_REF_MS: 500,
  ARRIVE_MS: 240,
  GROUP_GAP_MS: 80,
  LOOP_PAUSE_MS: 1200,
  FIRST_FLOW_DELAY_MS: 400,
  METRIC_TWEEN_MS: 600,
} as const;

export type Timing = { readonly [K in keyof typeof TIMING]: number };
