// Static server for e2e and Lighthouse that mirrors Vercel's cleanUrls: /about → about.html,
// unknown paths → 404.html with status 404. Usage: node scripts/serve.mjs <dir> <port>
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize, resolve } from "node:path";

const root = resolve(process.argv[2] ?? "dist");
const port = Number(process.argv[3] ?? 4321);
const TYPES = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".woff2": "font/woff2",
  ".xml": "application/xml",
  ".txt": "text/plain; charset=utf-8",
  ".json": "application/json",
  ".webmanifest": "application/manifest+json",
};

function resolveFile(pathname) {
  const clean = normalize(decodeURIComponent(pathname)).replace(/^(\.\.[/\\])+/, "");
  const candidates = clean === "/" ? ["index.html"] : [clean, `${clean}.html`, join(clean, "index.html")];
  for (const c of candidates) {
    const file = join(root, c);
    if (file.startsWith(root) && existsSync(file) && statSync(file).isFile()) return file;
  }
  return null;
}

createServer((req, res) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  if (url.pathname.length > 1 && url.pathname.endsWith("/")) {
    res.writeHead(308, { Location: url.pathname.slice(0, -1) + url.search });
    res.end();
    return;
  }
  const file = resolveFile(url.pathname);
  const target = file ?? join(root, "404.html");
  const status = file ? 200 : 404;
  const type = TYPES[extname(target)] ?? "application/octet-stream";
  const cache = url.pathname.startsWith("/_astro/") ? "public, max-age=31536000, immutable" : "no-cache";
  res.writeHead(status, { "Content-Type": type, "Cache-Control": cache });
  createReadStream(target).pipe(res);
}).listen(port, "127.0.0.1", () => console.log(`serving ${root} on http://127.0.0.1:${port}`));
