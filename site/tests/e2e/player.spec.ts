import { expect, test } from "@playwright/test";
import { guideTitle, lesson, LESSON_PATH, openLesson } from "./helpers";

const step = (i: number) => lesson.steps[i]!;

test("arrow keys step through the lesson and the URL follows", async ({ page, isMobile }) => {
  test.skip(isMobile, "keyboard shortcuts are a desktop concern");
  await openLesson(page);
  await expect(guideTitle(page)).toHaveText(step(0).title);
  await page.keyboard.press("ArrowRight");
  await expect(guideTitle(page)).toHaveText(step(1).title);
  await expect(page).toHaveURL(`${LESSON_PATH}?step=${step(1).id}`);
  await page.keyboard.press("End");
  await expect(guideTitle(page)).toHaveText(step(7).title);
  await page.keyboard.press("ArrowLeft");
  await expect(guideTitle(page)).toHaveText(step(6).title);
  await page.keyboard.press("Home");
  await expect(page).toHaveURL(LESSON_PATH);
});

test("the stepper jumps straight to a step", async ({ page, isMobile }) => {
  await openLesson(page);
  const target = page.getByRole("button", { name: `Step 5 of 8: ${step(4).title}` });
  if (isMobile) await target.tap();
  else await target.click();
  await expect(guideTitle(page)).toHaveText(step(4).title);
  await expect(target).toHaveAttribute("aria-current", "step");
});

test("a deep link opens step 6 with deltas against step 5", async ({ page }) => {
  await openLesson(page, "?step=tool-sprawl");
  await expect(guideTitle(page)).toHaveText(step(5).title);
  const tokens = page.locator('[data-metric="tokens_per_request"]');
  await expect(tokens.locator(".chip__value")).toHaveText("4,900 tokens");
  await expect(tokens.locator(".chip__dvalue")).toHaveText("+3,450");
  await expect(tokens).toHaveClass(/chip--regressed/);
});

test("an unknown step falls back to the first one", async ({ page }) => {
  await openLesson(page, "?step=nope");
  await expect(guideTitle(page)).toHaveText(step(0).title);
  await expect(page).toHaveURL(LESSON_PATH);
});

test("steps replace history, so Back leaves the lesson", async ({ page, isMobile }) => {
  await page.goto("/");
  await openLesson(page);
  const next = isMobile ? page.locator(".stepbar__btn--next") : page.getByRole("button", { name: "Next step" });
  await next.click();
  await next.click();
  await expect(guideTitle(page)).toHaveText(step(2).title);
  await page.goBack();
  await expect(page).toHaveURL("/");
});

test("pause and replay", async ({ page }) => {
  await openLesson(page, "?step=validate-and-retry");
  const pause = page.getByRole("button", { name: "Pause", exact: true });
  await pause.click();
  const play = page.getByRole("button", { name: "Play", exact: true });
  await expect(play).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".stage__paused")).toBeVisible();
  await expect(page.locator(".dg-order").first()).toBeVisible();
  await play.click();
  await page.getByRole("button", { name: "Replay" }).click();
  await expect(page.locator(".dg-token").first()).toBeVisible({ timeout: 5000 });
});

test("the shortcuts dialog opens with ? and closes with Escape", async ({ page, isMobile }) => {
  test.skip(isMobile, "keyboard shortcuts are a desktop concern");
  await openLesson(page);
  await page.keyboard.press("?");
  const dialog = page.getByRole("dialog", { name: "Keyboard shortcuts" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("ArrowRight");
  await expect(guideTitle(page)).toHaveText(step(0).title);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});
