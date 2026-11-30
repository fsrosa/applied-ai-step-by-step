import { expect, test } from "@playwright/test";
import { lesson, LESSON_PATH } from "./helpers";

test("the home page leads to the first lesson", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("measured step by step");
  await page.getByRole("link", { name: `Start with ${lesson.title}` }).click();
  await expect(page).toHaveURL(LESSON_PATH);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(lesson.title);
});

test("coming-soon lessons are listed but not linked", async ({ page }) => {
  await page.goto(LESSON_PATH);
  const catalog = page.getByRole("navigation", { name: "Lessons", exact: true });
  await expect(catalog.getByText("Evals: from dataset to regression in CI")).toBeVisible();
  await expect(catalog.getByRole("link", { name: /Evals: from dataset/ })).toHaveCount(0);
  await expect(catalog.getByRole("link", { name: new RegExp(lesson.title.replace(/[&]/g, ".")) })).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("the pager moves to the next routable lesson", async ({ page }) => {
  await page.goto(LESSON_PATH);
  const pager = page.getByRole("navigation", { name: "Other lessons" });
  await pager.getByRole("link", { name: /Next lesson/ }).click();
  await expect(page).toHaveURL("/lessons/fixture-gateway-fallback");
  await expect(
    page.getByRole("navigation", { name: "Other lessons" }).getByRole("link", { name: /Previous lesson/ }),
  ).toBeVisible();
});

test("unknown pages render the 404 page", async ({ page }) => {
  const res = await page.goto("/lessons/does-not-exist");
  expect(res?.status()).toBe(404);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("This page does not exist");
});
