import { describe, expect, it } from "vitest";
import { otherTheme, resolveTheme, THEME_INIT_SCRIPT, THEME_STORAGE_KEY } from "./theme";

describe("theme", () => {
  it("an explicit choice wins over the system preference", () => {
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });

  it("follows the system when nothing valid is stored", () => {
    expect(resolveTheme(null, true)).toBe("dark");
    expect(resolveTheme("sepia", false)).toBe("light");
  });

  it("toggles between the two themes", () => {
    expect(otherTheme("light")).toBe("dark");
    expect(otherTheme("dark")).toBe("light");
  });

  it("the pre-paint script applies the same rule", () => {
    const run = (stored: string | null, prefersDark: boolean) => {
      const root = { dataset: {} as Record<string, string> };
      const fn = new Function("document", "localStorage", "matchMedia", THEME_INIT_SCRIPT);
      fn({ documentElement: root }, { getItem: (k: string) => (k === THEME_STORAGE_KEY ? stored : null) }, () => ({
        matches: prefersDark,
      }));
      return root.dataset["theme"];
    };
    expect(run(null, true)).toBe("dark");
    expect(run("light", true)).toBe("light");
    expect(run("bogus", false)).toBe("light");
  });
});
