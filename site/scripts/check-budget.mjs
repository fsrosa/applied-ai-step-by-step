#!/usr/bin/env node
/**
 * Bundle budget (spec §3.4): gzip size of the JS, CSS and HTML each page ships,
 * plus the font files. Usage: node scripts/check-budget.mjs [dir ...]
 * (defaults to dist and dist-preview, whichever exist).
 */
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { gzipSync } from "node:zlib";

const KB = 1024;
const BUDGET = {
  lessonJs: 110 * KB,
  pageJs: 3 * KB,
  css: 20 * KB,
  lessonHtml: 60 * KB,
  fontFiles: 3,
  fontBytes: 110 * KB,
};

const gz = (buf) => gzipSync(buf, { level: 9 }).length;
const fmt = (n) => `${(n / KB).toFixed(1)} KB`;

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

function attrs(html, re) {
  return [...html.matchAll(re)].map((m) => m[1]);
}

function checkDir(dir) {
  const failures = [];
  const files = walk(dir);
  const pages = files.filter((f) => f.endsWith(".html"));
  const asset = (url) => {
    const path = join(dir, url.replace(/^\//, "").split(/[?#]/)[0]);
    return existsSync(path) ? readFileSync(path) : null;
  };

  const rows = [];
  for (const page of pages) {
    const html = readFileSync(page, "utf8");
    const route = "/" + relative(dir, page).replace(/(index)?\.html$/, "");
    const isLesson = route.startsWith("/lessons/");
    if (route.startsWith("/dev/")) continue;

    const jsUrls = new Set([
      ...attrs(html, /<script[^>]*\bsrc="([^"]+)"/g),
      ...attrs(html, /<link[^>]*rel="modulepreload"[^>]*href="([^"]+)"/g),
      ...attrs(html, /\bcomponent-url="([^"]+)"/g),
      ...attrs(html, /\brenderer-url="([^"]+)"/g),
    ]);
    // Static imports of the island entry points are fetched too.
    const queue = [...jsUrls];
    while (queue.length) {
      const url = queue.pop();
      const buf = asset(url);
      if (!buf) continue;
      for (const dep of buf.toString().matchAll(/(?:from|import)\s*"(\.\/[^"]+\.js)"/g)) {
        const next = new URL(dep[1], `http://x${url}`).pathname;
        if (!jsUrls.has(next)) {
          jsUrls.add(next);
          queue.push(next);
        }
      }
    }
    const inlineJs = attrs(
      html,
      /<script(?![^>]*\bsrc=)(?![^>]*type="application\/ld\+json")[^>]*>([\s\S]*?)<\/script>/g,
    )
      .map((s) => gz(Buffer.from(s)))
      .reduce((a, b) => a + b, 0);
    const js =
      [...jsUrls]
        .map((u) => asset(u))
        .filter(Boolean)
        .reduce((a, b) => a + gz(b), 0) + inlineJs;

    const css =
      attrs(html, /<link[^>]*rel="stylesheet"[^>]*href="([^"]+)"/g)
        .map((u) => asset(u))
        .filter(Boolean)
        .reduce((a, b) => a + gz(b), 0) +
      attrs(html, /<style[^>]*>([\s\S]*?)<\/style>/g).reduce((a, s) => a + gz(Buffer.from(s)), 0);
    const htmlGz = gz(Buffer.from(html));

    const jsBudget = isLesson ? BUDGET.lessonJs : BUDGET.pageJs;
    if (js > jsBudget) failures.push(`${route}: JS ${fmt(js)} > ${fmt(jsBudget)}`);
    if (css > BUDGET.css) failures.push(`${route}: CSS ${fmt(css)} > ${fmt(BUDGET.css)}`);
    if (isLesson && htmlGz > BUDGET.lessonHtml)
      failures.push(`${route}: HTML ${fmt(htmlGz)} > ${fmt(BUDGET.lessonHtml)}`);
    rows.push({ route, js: fmt(js), css: fmt(css), html: fmt(htmlGz) });
  }

  const fonts = files.filter((f) => f.endsWith(".woff2"));
  const fontBytes = fonts.reduce((a, f) => a + statSync(f).size, 0);
  if (fonts.length > BUDGET.fontFiles) failures.push(`fonts: ${fonts.length} files > ${BUDGET.fontFiles}`);
  if (fontBytes > BUDGET.fontBytes) failures.push(`fonts: ${fmt(fontBytes)} > ${fmt(BUDGET.fontBytes)}`);

  console.log(`\n${dir} (gzip)`);
  console.table(rows);
  console.log(`fonts: ${fonts.length} woff2, ${fmt(fontBytes)}`);
  return failures;
}

const dirs = process.argv.slice(2);
const targets = dirs.length ? dirs : ["dist", "dist-preview"].filter((d) => existsSync(d));
if (!targets.length) {
  console.error("No build output found. Run npm run build first.");
  process.exit(1);
}
const failures = targets.flatMap(checkDir);
if (failures.length) {
  console.error(`\nBudget exceeded:\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
console.log("\nAll pages within budget.");
