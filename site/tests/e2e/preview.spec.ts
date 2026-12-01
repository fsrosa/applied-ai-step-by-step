import { expect, test } from "@playwright/test";
import { LESSON_PATH } from "./helpers";

test("preview builds are marked and not indexed", async ({ page }) => {
  await page.goto(LESSON_PATH);
  await expect(page.getByText("Illustrative numbers")).toHaveCount(0);
  await expect(page.getByText("PREVIEW", { exact: true })).toBeVisible();
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", "noindex, nofollow");
});
