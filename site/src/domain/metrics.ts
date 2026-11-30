/**
 * Metric formatting, deltas and chip models (contract spec §5.3, §5.4).
 *
 * Numbers are rounded on their shortest decimal representation (JS `String(v)`, identical
 * digits to Python `repr`), scaled by moving the decimal point and rounded half-up on the
 * magnitude in BigInt arithmetic. No float multiply, `toFixed`, `Math.round` or `Intl`:
 * those round the binary value and disagree with `contract/fixtures/format-vectors.json`.
 */
import type { Lesson, Measurement, MetricDef } from "@contract/lesson";

export const NOT_MEASURED = "\u2014";
export const MINUS = "\u2212";

/** An exact decimal: (−1)^negative × digits × 10^exp. */
export interface Decimal {
  readonly negative: boolean;
  readonly digits: string;
  readonly exp: number;
}

export function decimalOf(value: number): Decimal {
  if (!Number.isFinite(value)) throw new RangeError(`not a finite number: ${value}`);
  let s = String(value);
  const negative = s.startsWith("-");
  if (negative) s = s.slice(1);
  const [mantissa = "0", exponent = "0"] = s.split("e");
  const [whole = "0", fraction = ""] = mantissa.split(".");
  const digits = (whole + fraction).replace(/^0+(?=\d)/, "");
  return { negative: negative && /[1-9]/.test(digits), digits, exp: Number(exponent) - fraction.length };
}

export function shiftDecimal(d: Decimal, places: number): Decimal {
  return { ...d, exp: d.exp + places };
}

function isZero(d: Decimal): boolean {
  return !/[1-9]/.test(d.digits);
}

/** Magnitude rounded half-up to `precision` decimals, as an integer count of 10^-precision. */
export function roundUnits(d: Decimal, precision: number): bigint {
  const shift = d.exp + precision;
  if (shift >= 0) return BigInt(d.digits + "0".repeat(shift));
  const keep = d.digits.length + shift;
  const kept = keep > 0 ? BigInt(d.digits.slice(0, keep)) : 0n;
  const firstDropped = keep >= 0 ? (d.digits[keep] ?? "0") : "0";
  return kept + (firstDropped >= "5" ? 1n : 0n);
}

function groupThousands(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

/** Unsigned magnitude rendered with grouping and exactly `precision` decimals. */
function renderUnits(units: bigint, precision: number): string {
  const s = units.toString().padStart(precision + 1, "0");
  const whole = groupThousands(s.slice(0, s.length - precision));
  return precision > 0 ? `${whole}.${s.slice(s.length - precision)}` : whole;
}

/** Rounded string of a decimal with an ASCII `-` when negative; `−0` after rounding prints `0`. */
export function roundHalfUp(d: Decimal, precision: number): string {
  const units = roundUnits(d, precision);
  return (d.negative && units !== 0n ? "-" : "") + renderUnits(units, precision);
}

/** The single rounding primitive: `value` shifted by `shift` decimal places, `precision` decimals. */
export function formatNumber(value: number, precision: number, shift = 0): string {
  return roundHalfUp(shiftDecimal(decimalOf(value), shift), precision);
}

/** Exact `a − b` on decimal representations. */
export function subtractDecimal(a: Decimal, b: Decimal): Decimal {
  const exp = Math.min(a.exp, b.exp);
  const toInt = (d: Decimal) => {
    const n = BigInt(d.digits + "0".repeat(d.exp - exp));
    return d.negative ? -n : n;
  };
  const diff = toInt(a) - toInt(b);
  const negative = diff < 0n;
  return { negative, digits: (negative ? -diff : diff).toString(), exp };
}

function decimalToNumber(d: Decimal): number {
  return Number(`${d.negative ? "-" : ""}${d.digits}e${d.exp}`);
}

function magnitude(d: Decimal): Decimal {
  return { ...d, negative: false };
}

/** Unsigned display of a decimal in the metric's format (value or delta magnitude). */
function formatMagnitude(def: MetricDef, d: Decimal, kind: "value" | "delta"): string {
  const m = magnitude(d);
  switch (def.format) {
    case "percent":
      return kind === "value"
        ? `${roundHalfUp(shiftDecimal(m, 2), def.precision)}%`
        : `${roundHalfUp(shiftDecimal(m, 2), def.precision)} pp`;
    case "duration_ms": {
      const scale = 10n ** BigInt(def.precision);
      if (roundUnits(m, def.precision) < 1000n * scale) return `${roundHalfUp(m, def.precision)} ms`;
      return `${roundHalfUp(shiftDecimal(m, -3), 1)} s`;
    }
    case "usd":
      return `$${roundHalfUp(m, def.precision)}`;
    case "integer":
    case "decimal": {
      const n = roundHalfUp(m, def.precision);
      return kind === "value" && def.unit ? `${n} ${def.unit}` : n;
    }
  }
}

/** Display string of a metric value (contract §5.4). */
export function formatMetricValue(def: MetricDef, value: number | null): string {
  if (value === null) return NOT_MEASURED;
  const d = decimalOf(value);
  return (d.negative ? "-" : "") + formatMagnitude(def, d, "value");
}

export type Direction = "up" | "down" | "none";
export type Classification = "improved" | "regressed" | "unchanged";

export interface MetricDelta {
  /** Exact `next − prev` on the decimal representations. */
  readonly raw: Decimal;
  readonly rawValue: number;
  readonly direction: Direction;
  readonly classification: Classification;
}

/** Delta of a step against the step just before it in reading order (contract §5.3). */
export function metricDelta(
  def: MetricDef,
  prev: number | null,
  next: number | null,
  isFirstStep: boolean,
): MetricDelta | null {
  if (isFirstStep || prev === null || next === null) return null;
  const raw = subtractDecimal(decimalOf(next), decimalOf(prev));
  const direction: Direction = isZero(raw) ? "none" : raw.negative ? "down" : "up";
  const classification: Classification =
    direction === "none" ? "unchanged" : (direction === "up") === (def.better === "up") ? "improved" : "regressed";
  return { raw, rawValue: decimalToNumber(raw), direction, classification };
}

/** Signed delta (`+` / U+2212), percent in percentage points, `≈0` when it rounds away. */
export function formatMetricDelta(def: MetricDef, delta: MetricDelta): string {
  if (delta.direction === "none") return "0";
  const shown = formatMagnitude(def, delta.raw, "delta");
  if (!/[1-9]/.test(shown)) return "\u22480";
  return (delta.direction === "up" ? "+" : MINUS) + shown;
}

function spokenDelta(def: MetricDef, delta: MetricDelta, display: string): string {
  if (delta.classification === "unchanged") return "unchanged";
  const magnitudeText = display.replace(/^[+\u2212]/, "").replace(/ pp$/, " percentage points");
  const way = delta.direction === "up" ? "up" : "down";
  if (magnitudeText === "\u22480") return `${way} slightly, ${delta.classification}`;
  return `${way} ${magnitudeText}${def.format === "integer" || def.format === "decimal" ? (def.unit ? ` ${def.unit}` : "") : ""}, ${delta.classification}`;
}

export interface ChipModel {
  readonly id: string;
  readonly label: string;
  readonly description: string;
  readonly better: MetricDef["better"];
  readonly def: MetricDef;
  readonly value: number | null;
  readonly display: string;
  readonly delta: MetricDelta | null;
  readonly deltaDisplay: string | null;
  readonly srText: string;
  readonly measurement: Measurement | null;
}

/** One chip per declared metric, in declared order, with the delta against step `index − 1`. */
export function chipModels(lesson: Lesson, index: number): ChipModel[] {
  const step = lesson.steps[index];
  if (!step) return [];
  const prevStep = index > 0 ? lesson.steps[index - 1] : undefined;
  return lesson.metrics.map((def) => {
    const value = step.metrics[def.id] ?? null;
    const prev = prevStep ? (prevStep.metrics[def.id] ?? null) : null;
    const delta = metricDelta(def, prev, value, index === 0);
    const display = formatMetricValue(def, value);
    const deltaDisplay = delta ? formatMetricDelta(def, delta) : null;
    const spokenValue = value === null ? "not measured" : display;
    const srText =
      delta && deltaDisplay
        ? `${def.label} ${spokenValue}, ${spokenDelta(def, delta, deltaDisplay)}`
        : `${def.label} ${spokenValue}`;
    return {
      id: def.id,
      label: def.label,
      description: def.description,
      better: def.better,
      def,
      value,
      display,
      delta,
      deltaDisplay,
      srText,
      measurement: step.measurement,
    };
  });
}

/** Cubic ease-out interpolation, `t` clamped to 0..1. */
export function tweenNumber(from: number, to: number, t: number): number {
  const k = Math.min(1, Math.max(0, t));
  return from + (to - from) * (1 - (1 - k) ** 3);
}
