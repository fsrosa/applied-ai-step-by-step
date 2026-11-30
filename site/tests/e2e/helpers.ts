import type { Page } from "@playwright/test";
import type { Lesson } from "@contract/lesson";
import example from "../../../contract/fixtures/structured-outputs-tool-calling.example.json" with { type: "json" };

export const lesson = example as unknown as Lesson;
export const LESSON_PATH = `/lessons/${lesson.id}`;

export async function openLesson(page: Page, search = "") {
  await page.goto(`${LESSON_PATH}${search}`);
  await page.locator(".player[data-hydrated]").waitFor();
}

export function guideTitle(page: Page) {
  return page.locator("#guide-title");
}
