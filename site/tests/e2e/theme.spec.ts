import { expect, test } from "@playwright/test";

test("follows the system theme until the reader picks one", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.emulateMedia({ colorScheme: "light" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("the toggle persists across reloads", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.goto("/about");
  const toggle = page.getByRole("button", { name: "Dark theme" });
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await toggle.click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("the theme is applied before first paint", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await page.addInitScript(() => {
    localStorage.setItem("aai:theme", "dark");
    requestAnimationFrame(() => {
      (window as unknown as { firstFrameTheme?: string | undefined }).firstFrameTheme =
        document.documentElement.dataset["theme"];
    });
  });
  await page.goto("/");
  await expect
    .poll(() => page.evaluate(() => (window as unknown as { firstFrameTheme?: string | undefined }).firstFrameTheme))
    .toBe("dark");
});
