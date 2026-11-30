// Visual QA: full-page screenshots of the key pages in both themes, desktop and mobile.
// Usage: node scripts/screenshots.mjs [baseUrl] [outDir]
import { mkdirSync } from "node:fs";
import { chromium } from "@playwright/test";

const base = process.argv[2] ?? "http://localhost:4321";
const out = process.argv[3] ?? "/tmp/aai-screens";
mkdirSync(out, { recursive: true });

const pages = [
  ["home", "/"],
  ["lesson", "/lessons/structured-outputs-tool-calling"],
  ["lesson-step6", "/lessons/structured-outputs-tool-calling?step=tool-sprawl"],
  ["fixture", "/lessons/fixture-gateway-fallback?step=fallback"],
  ["kitchen", "/dev/kitchen-sink?step=" + (process.env.KS_STEP ?? "")],
  ["about", "/about"],
  ["404", "/404"],
];
const only = process.env.ONLY?.split(",");
const viewports = [
  ["desktop", { width: 1440, height: 900 }, false],
  ["tablet", { width: 1024, height: 768 }, false],
  ["mobile", { width: 390, height: 844 }, true],
];

const browser = await chromium.launch();
const shots = [];
for (const theme of ["light", "dark"]) {
  for (const [vpName, viewport, isMobile] of viewports) {
    const ctx = await browser.newContext({
      viewport,
      deviceScaleFactor: 2,
      isMobile,
      hasTouch: isMobile,
      colorScheme: theme,
    });
    const page = await ctx.newPage();
    for (const [name, path] of pages) {
      if (only && !only.includes(name)) continue;
      await page.goto(base + path, { waitUntil: "networkidle" });
      if (path.startsWith("/lessons") || path.startsWith("/dev")) {
        await page.waitForSelector("[data-hydrated]");
        await page.waitForTimeout(Number(process.env.WAIT ?? 1500));
      }
      const file = `${out}/${name}-${theme}-${vpName}.png`;
      if (process.env.STAGE === "1" && (await page.locator(".stage").count()) > 0) {
        await page.locator(".stage").screenshot({ path: file });
      } else {
        await page.screenshot({ path: file, fullPage: process.env.FULL !== "0" });
      }
      shots.push(file);
    }
    await ctx.close();
  }
}
await browser.close();
console.log(shots.join("\n"));
