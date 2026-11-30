import { defineConfig, devices } from "@playwright/test";

const PREVIEW_PORT = 4329;
const PRODUCTION_PORT = 4330;
const preview = `http://127.0.0.1:${PREVIEW_PORT}`;
const production = `http://127.0.0.1:${PRODUCTION_PORT}`;
const webkit = process.env.E2E_WEBKIT !== "0";

export default defineConfig({
  testDir: "tests/e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { trace: "retain-on-failure" },
  projects: [
    {
      name: "desktop-chromium",
      testIgnore: /production\.spec/,
      use: { ...devices["Desktop Chrome"], baseURL: preview, viewport: { width: 1440, height: 900 } },
    },
    {
      name: "mobile-chromium",
      testMatch: /(mobile|player|a11y)\.spec/,
      use: { ...devices["Pixel 7"], baseURL: preview },
    },
    ...(webkit
      ? [
          {
            name: "mobile-webkit",
            testMatch: /(mobile|player)\.spec/,
            use: { ...devices["iPhone 14"], baseURL: preview },
          },
        ]
      : []),
    {
      name: "production",
      testMatch: /production\.spec/,
      use: { ...devices["Desktop Chrome"], baseURL: production },
    },
  ],
  webServer: [
    {
      command: `node scripts/serve.mjs dist-preview ${PREVIEW_PORT}`,
      url: preview,
      reuseExistingServer: !process.env.CI,
    },
    {
      command: `node scripts/serve.mjs dist ${PRODUCTION_PORT}`,
      url: production,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
