import { expect, test } from "@playwright/test";
import { chipModels } from "../../src/domain/metrics";
import { guideTitle, lesson, openLesson } from "./helpers";

test.use({ reducedMotion: "reduce" });

test("chip values and deltas match the fixture on every step", async ({ page }) => {
  await openLesson(page);
  for (let i = 0; i < lesson.steps.length; i++) {
    if (i > 0) await page.getByRole("button", { name: "Next step" }).click();
    await expect(guideTitle(page)).toHaveText(lesson.steps[i]!.title);
    for (const chip of chipModels(lesson, i)) {
      const el = page.locator(`[data-metric="${chip.id}"]`);
      await expect(el.locator(".chip__value"), `${chip.id} on step ${i + 1}`).toHaveText(chip.display);
      await expect(el.locator("[data-sr-text]")).toHaveText(chip.srText);
      if (chip.deltaDisplay) await expect(el.locator(".chip__dvalue")).toHaveText(chip.deltaDisplay);
      else await expect(el.locator(".chip__dnone")).toBeVisible();
    }
  }
});

test("reduced motion shows order markers and the sequence instead of moving tokens", async ({ page }) => {
  await openLesson(page, "?step=validate-and-retry");
  await expect(page.locator(".dg-order").first()).toBeVisible();
  await expect(page.locator(".dg-token")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Sequence" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pause" })).toBeDisabled();
});
