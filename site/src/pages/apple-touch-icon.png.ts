import type { APIRoute } from "astro";
import { renderTouchIcon } from "../og/render";

export const GET: APIRoute = () =>
  new Response(new Uint8Array(renderTouchIcon()), { headers: { "Content-Type": "image/png" } });
