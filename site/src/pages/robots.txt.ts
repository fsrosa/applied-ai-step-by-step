import type { APIRoute } from "astro";
import { getSiteContent } from "../content/sources";

export const GET: APIRoute = ({ site }) => {
  const content = getSiteContent();
  const body = content.noindex
    ? "User-agent: *\nDisallow: /\n"
    : `User-agent: *\nAllow: /\n${content.mode === "production" && site ? `\nSitemap: ${new URL("sitemap-index.xml", site).toString()}\n` : ""}`;
  return new Response(body, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
};
