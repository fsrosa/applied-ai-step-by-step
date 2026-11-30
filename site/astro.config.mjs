// @ts-check
import { fileURLToPath } from "node:url";
import { defineConfig } from "astro/config";
import react from "@astrojs/react";
import sitemap from "@astrojs/sitemap";
import { contentModeFrom } from "./src/domain/catalog-nav.ts";

const env = process.env;
const isDev = process.argv.includes("dev");
const mode = contentModeFrom({ CONTENT_MODE: env.CONTENT_MODE, VERCEL_ENV: env.VERCEL_ENV, isDev });

const site =
  env.PUBLIC_SITE_URL ||
  (env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${env.VERCEL_PROJECT_PRODUCTION_URL}` : "http://localhost:4321");

export default defineConfig({
  site,
  output: "static",
  outDir: env.OUT_DIR || "dist",
  trailingSlash: "never",
  build: { format: "file" },
  devToolbar: { enabled: false },
  prefetch: false,
  integrations: [
    react(),
    ...(mode === "production"
      ? [sitemap({ filter: (page) => !page.includes("/dev/") && !page.includes("/404") })]
      : []),
  ],
  vite: {
    resolve: {
      alias: {
        "@contract": fileURLToPath(new URL("../contract/ts", import.meta.url)),
      },
    },
    server: { fs: { allow: [".."] } },
    define: {
      "import.meta.env.CONTENT_MODE": JSON.stringify(mode),
    },
  },
});
