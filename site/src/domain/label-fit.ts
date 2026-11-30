/** Label fitting without a DOM: per-face average glyph widths (em units). */

export type Face = "sans" | "mono";

const MONO_EM = 0.6;
const NARROW = new Set([..."il.,:;'|!()[]{}`ijtf"]);
const WIDE = new Set([..."mwMW@%"]);

function sansWidth(ch: string): number {
  if (ch === " ") return 0.26;
  if (NARROW.has(ch)) return 0.3;
  if (WIDE.has(ch)) return 0.85;
  if (/[0-9]/.test(ch)) return 0.57;
  if (/[A-Z]/.test(ch)) return 0.64;
  if (ch === "_" || ch === "-") return 0.42;
  return 0.53;
}

export function estimateTextWidth(text: string, fontSize: number, face: Face): number {
  if (face === "mono") return [...text].length * MONO_EM * fontSize;
  let em = 0;
  for (const ch of text) em += sansWidth(ch);
  return em * fontSize;
}

const ELLIPSIS = "\u2026";

export function fitLabel(
  text: string,
  maxWidth: number,
  fontSize: number,
  face: Face,
): { text: string; truncated: boolean } {
  if (estimateTextWidth(text, fontSize, face) <= maxWidth) return { text, truncated: false };
  const chars = [...text];
  while (chars.length > 0 && estimateTextWidth(chars.join("") + ELLIPSIS, fontSize, face) > maxWidth) chars.pop();
  return { text: chars.join("").trimEnd() + ELLIPSIS, truncated: true };
}
