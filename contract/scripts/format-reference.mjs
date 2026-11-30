// Reference JavaScript implementation of spec §5.4 (metric value formatting).
// Not shipped: it proves the documented decimal-string algorithm reproduces
// contract/fixtures/format-vectors.json outside Python. Run: node contract/scripts/format-reference.mjs
import { readFileSync } from "node:fs";

const NOT_MEASURED = "\u2014";

// Shortest round-trip decimal of a float64 as digits × 10^exp (String() gives the same digits as Python repr).
function shortestDecimal(value) {
  let s = String(value);
  const negative = s.startsWith("-");
  if (negative) s = s.slice(1);
  const [mantissa, exponent = "0"] = s.split("e");
  const [whole, fraction = ""] = mantissa.split(".");
  return { negative, digits: whole + fraction, exp: Number(exponent) - fraction.length };
}

// round(value × 10^scale) to `precision` decimals, half-up on the magnitude; returns an integer count of 10^-precision units.
function roundUnits(d, scale, precision) {
  const shift = d.exp + scale + precision;
  if (shift >= 0) return BigInt(d.digits + "0".repeat(shift));
  const keep = d.digits.length + shift;
  const kept = keep > 0 ? BigInt(d.digits.slice(0, keep)) : 0n;
  const firstDropped = keep >= 0 ? d.digits[keep] : "0";
  return kept + (firstDropped >= "5" ? 1n : 0n);
}

function render(units, precision, negative) {
  const s = units.toString().padStart(precision + 1, "0");
  const whole = s.slice(0, s.length - precision).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const fraction = precision > 0 ? "." + s.slice(s.length - precision) : "";
  return (negative && units !== 0n ? "-" : "") + whole + fraction;
}

export function formatValue(value, metric) {
  if (value === null) return NOT_MEASURED;
  const d = shortestDecimal(value);
  const number = (scale, precision) => render(roundUnits(d, scale, precision), precision, d.negative);
  switch (metric.format) {
    case "percent":
      return number(2, metric.precision) + "%";
    case "duration_ms":
      if (roundUnits(d, 0, metric.precision) < 1000n * 10n ** BigInt(metric.precision)) {
        return number(0, metric.precision) + " ms";
      }
      return number(-3, 1) + " s";
    case "usd":
      return "$" + number(0, metric.precision);
    default: {
      const n = number(0, metric.precision);
      return metric.unit ? n + " " + metric.unit : n;
    }
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const path = new URL("../fixtures/format-vectors.json", import.meta.url);
  const vectors = JSON.parse(readFileSync(path, "utf8"));
  const mismatches = vectors
    .map((v) => ({ case: v.case, expected: v.expected, got: formatValue(v.value, v.metric) }))
    .filter((r) => r.got !== r.expected);
  console.log(JSON.stringify({ cases: vectors.length, mismatches }));
  process.exit(mismatches.length ? 1 : 0);
}
