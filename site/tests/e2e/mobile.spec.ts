import { expect, test } from "@playwright/test";
import { guideTitle, lesson, openLesson } from "./helpers";

test.skip(({ isMobile }) => !isMobile, "mobile layout only");

test("the lesson drawer opens and returns focus when closed", async ({ page }) => {
  await openLesson(page);
  const opener = page.getByRole("button", { name: "Open the lesson list" });
  await opener.click();
  const drawer = page.getByRole("dialog", { name: "Lesson list" });
  await expect(drawer).toBeVisible();
  await expect(drawer.getByText("Observability with Langfuse")).toBeVisible();
  await page.getByRole("button", { name: "Close the lesson list" }).click();
  await expect(drawer).toBeHidden();
  await expect(opener).toBeFocused();
});

test("the sticky step bar moves between steps", async ({ page }) => {
  await openLesson(page);
  const bar = page.getByRole("group", { name: "Step navigation" });
  await expect(bar).toBeVisible();
  await bar.getByRole("button", { name: "Next" }).click();
  await expect(guideTitle(page)).toHaveText(lesson.steps[1]!.title);
  await expect(bar).toContainText("2 / 8");
  const box = await bar.boundingBox();
  const viewport = page.viewportSize();
  expect(box && viewport && Math.round(box.y + box.height)).toBe(viewport?.height);
});

test("a swipe on the stage changes step", async ({ page }) => {
  await openLesson(page);
  const stage = page.locator(".stage__scroll");
  const box = (await stage.boundingBox())!;
  const y = box.y + box.height / 2;
  await stage.dispatchEvent("touchstart", {
    touches: [{ identifier: 1, clientX: box.x + 300, clientY: y }],
    changedTouches: [{ identifier: 1, clientX: box.x + 300, clientY: y }],
  });
  await stage.dispatchEvent("touchend", {
    touches: [],
    changedTouches: [{ identifier: 1, clientX: box.x + 120, clientY: y + 5 }],
  });
  await expect(guideTitle(page)).toHaveText(lesson.steps[1]!.title);
});
