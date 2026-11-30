/** "Trace" palette (design.md §2), mirrored by `src/styles/tokens.css`; a test keeps them equal. */

export const TOKEN_NAMES = [
  "bg",
  "surface",
  "surface-sunken",
  "grid-dot",
  "border",
  "border-strong",
  "text",
  "text-muted",
  "text-subtle",
  "accent",
  "accent-text",
  "accent-tint",
  "on-accent",
  "response",
  "improved",
  "improved-tint",
  "regressed",
  "regressed-tint",
  "warning",
  "warning-tint",
  "error",
] as const;

export type TokenName = (typeof TOKEN_NAMES)[number];
export type Palette = Readonly<Record<TokenName, string>>;
export type ThemeName = "light" | "dark";

export const PALETTES: Readonly<Record<ThemeName, Palette>> = {
  light: {
    bg: "#F5F7FA",
    surface: "#FFFFFF",
    "surface-sunken": "#EDF1F5",
    "grid-dot": "#BFC8D3",
    border: "#D5DCE4",
    "border-strong": "#7F8B9A",
    text: "#0E1620",
    "text-muted": "#46525F",
    "text-subtle": "#5F6B7A",
    accent: "#1F5BD6",
    "accent-text": "#1A4FBC",
    "accent-tint": "#E9F0FD",
    "on-accent": "#FFFFFF",
    response: "#0A7468",
    improved: "#137A3A",
    "improved-tint": "#E9F5EE",
    regressed: "#B4231B",
    "regressed-tint": "#FCEDEB",
    warning: "#A35A00",
    "warning-tint": "#FBF1E3",
    error: "#C0271D",
  },
  dark: {
    bg: "#0A0D11",
    surface: "#11151B",
    "surface-sunken": "#0D1116",
    "grid-dot": "#2A3440",
    border: "#232B35",
    "border-strong": "#5B6878",
    text: "#E6EBF1",
    "text-muted": "#A6B1BF",
    "text-subtle": "#8693A3",
    accent: "#6B9DFF",
    "accent-text": "#8AB2FF",
    "accent-tint": "#121E33",
    "on-accent": "#0A0D11",
    response: "#3CC4B2",
    improved: "#4CC383",
    "improved-tint": "#0F2219",
    regressed: "#FF7B70",
    "regressed-tint": "#2A1513",
    warning: "#F2B142",
    "warning-tint": "#2A1F0C",
    error: "#FF6D61",
  },
};

function channel(c: number): number {
  const s = c / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

export function relativeLuminance(hex: string): number {
  const m = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!m) throw new Error(`not a #rrggbb colour: ${hex}`);
  const n = parseInt(m[1] as string, 16);
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255);
}

export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [relativeLuminance(a), relativeLuminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

/** Pairs from design.md §2.3: [foreground, background, minimum ratio]. */
export const CONTRAST_PAIRS: readonly [TokenName, TokenName, number][] = [
  ["text", "surface", 4.5],
  ["text", "bg", 4.5],
  ["text-muted", "surface", 4.5],
  ["text-muted", "surface-sunken", 4.5],
  ["text-subtle", "surface", 4.5],
  ["text-subtle", "surface-sunken", 4.5],
  ["text-subtle", "bg", 4.5],
  ["accent-text", "surface", 4.5],
  ["accent-text", "bg", 4.5],
  ["accent-text", "accent-tint", 4.5],
  ["accent", "surface", 3],
  ["on-accent", "accent", 4.5],
  ["response", "surface-sunken", 3],
  ["improved", "improved-tint", 4.5],
  ["regressed", "regressed-tint", 4.5],
  ["warning", "warning-tint", 4.5],
  ["error", "surface", 4.5],
  ["border-strong", "surface", 3],
  ["text", "accent-tint", 4.5],
];
