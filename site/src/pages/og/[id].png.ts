import type { APIRoute, GetStaticPaths } from "astro";
import { getSiteContent } from "../../content/sources";
import { lessonOgCard } from "../../og/cards";
import { renderOgPng } from "../../og/render";

export const getStaticPaths = (() =>
  getSiteContent().nav.routable.map((id) => ({ params: { id } }))) satisfies GetStaticPaths;

export const GET: APIRoute = async ({ params }) => {
  const png = await renderOgPng(lessonOgCard(getSiteContent(), params.id as string));
  return new Response(new Uint8Array(png), { headers: { "Content-Type": "image/png" } });
};
