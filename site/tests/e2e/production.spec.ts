import { expect, test } from "@playwright/test";

test("with no ready lessons, home lists every lesson as coming soon", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("First lessons are being measured")).toBeVisible();
  await expect(page.locator(".track__link.is-soon")).toHaveCount(9);
  await expect(page.locator("a.track__link")).toHaveCount(0);
  await expect(page.getByText("PREVIEW", { exact: true })).toHaveCount(0);
  await expect(page.locator('meta[name="robots"]')).toHaveCount(0);
});

test("lesson, fixture and dev pages do not exist", async ({ page }) => {
  for (const path of [
    "/lessons/structured-outputs-tool-calling",
    "/lessons/fixture-gateway-fallback",
    "/dev/kitchen-sink",
  ]) {
    const res = await page.goto(path);
    expect(res?.status(), path).toBe(404);
  }
});

test("robots and sitemap are published without lessons", async ({ request }) => {
  const robots = await (await request.get("/robots.txt")).text();
  expect(robots).toContain("Allow: /");
  expect(robots).toContain("sitemap-index.xml");
  const sitemap = await request.get("/sitemap-0.xml");
  expect(sitemap.ok()).toBe(true);
  const xml = await sitemap.text();
  expect(xml).not.toContain("/lessons/");
  expect(xml).not.toContain("/dev/");
  expect(xml).toContain("/about");
});
