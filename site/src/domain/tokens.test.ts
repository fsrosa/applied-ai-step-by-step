import { readFileSync } from "node:fs";
import { CONTRAST_PAIRS, PALETTES, TOKEN_NAMES, contrastRatio, relativeLuminance } from "./tokens";

const css = readFileSync(new URL("../styles/tokens.css", import.meta.url), "utf8");

function cssBlock(theme: "light" | "dark"): Record<string, string> {
  const m = new RegExp(`/\\* theme:${theme} \\*/([\\s\\S]*?)/\\* end:${theme} \\*/`).exec(css);
  if (!m) throw new Error(`no ${theme} block in tokens.css`);
  return Object.fromEntries(
    [...(m[1] as string).matchAll(/--([a-z-]+):\s*(#[0-9A-Fa-f]{6});/g)].map((x) => [
      x[1],
      (x[2] as string).toUpperCase(),
    ]),
  );
}

describe("design tokens", () => {
  for (const theme of ["light", "dark"] as const) {
    it(`tokens.css and tokens.ts agree in the ${theme} theme`, () => {
      const block = cssBlock(theme);
      for (const name of TOKEN_NAMES) expect(block[name], name).toBe(PALETTES[theme][name]);
    });

    for (const [fg, bg, min] of CONTRAST_PAIRS) {
      it(`${theme}: ${fg} on ${bg} meets ${min}:1`, () => {
        expect(contrastRatio(PALETTES[theme][fg], PALETTES[theme][bg])).toBeGreaterThanOrEqual(min);
      });
    }
  }

  it("computes WCAG contrast", () => {
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21);
    expect(contrastRatio("#FFFFFF", "#FFFFFF")).toBe(1);
    expect(() => relativeLuminance("red")).toThrow();
  });
});
