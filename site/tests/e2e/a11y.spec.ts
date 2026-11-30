import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { LESSON_PATH } from "./helpers";

const PAGES = [
  "/",
  LESSON_PATH,
  `${LESSON_PATH}?step=tool-sprawl`,
  "/lessons/fixture-gateway-fallback",
  "/about",
  "/404",
];

for (const theme of ["light", "dark"] as const) {
  for (const path of PAGES) {
    test(`${path} has no serious accessibility violations (${theme})`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      await page.goto(path);
      if (path.startsWith("/lessons")) await page.locator(".player[data-hydrated]").waitFor();
      const results = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      expect(
        serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`),
        "serious or critical axe violations",
      ).toEqual([]);
    });
  }
}
