import type { APIRoute } from "astro";
import { defaultOgCard } from "../../og/cards";
import { renderOgPng } from "../../og/render";

export const GET: APIRoute = async () => {
  const png = await renderOgPng(defaultOgCard());
  return new Response(new Uint8Array(png), { headers: { "Content-Type": "image/png" } });
};
