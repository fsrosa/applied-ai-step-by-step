/**
 * Adapter: reads lesson JSON at build time with Vite globs (HMR in dev when the lab re-exports).
 * The site trusts `lesson-contract check`; only the schema_version is gated here.
 */
import { contentModeFrom } from "../domain/catalog-nav";
import { siteFixtures } from "../dev/fixtures";
import { buildSiteContent, loadSources, type SiteContent } from "./site-content";

const lessonFiles = import.meta.glob("../../../lessons/*.json", { eager: true, import: "default" });
const fixtureFiles = import.meta.glob("../../../contract/fixtures/*.example.json", { eager: true, import: "default" });

let cached: SiteContent | null = null;

export function getSiteContent(): SiteContent {
  if (cached) return cached;
  const mode = contentModeFrom({
    CONTENT_MODE: import.meta.env.CONTENT_MODE as string | undefined,
    VERCEL_ENV: process.env.VERCEL_ENV,
    isDev: import.meta.env.DEV,
  });
  cached = buildSiteContent(loadSources({ lessonFiles, fixtureFiles, siteFixtures }), mode, process.env.NOINDEX);
  return cached;
}
