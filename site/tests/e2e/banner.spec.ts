import { expect, test } from "@playwright/test";
import { LESSON_PATH } from "./helpers";

test("placeholder lessons say their numbers are illustrative", async ({ page }) => {
  await page.goto(LESSON_PATH);
  const banner = page.getByRole("note");
  await expect(banner).toContainText("Illustrative numbers");
  await expect(page.getByText("PREVIEW", { exact: true })).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
});
