/**
 * Adapter: Open Graph cards (design.md §9) with satori → resvg at build time.
 * Always dark, so the card stands out in a light feed.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import type { Layout, Scene } from "@contract/lesson";
import { Resvg } from "@resvg/resvg-js";
import satori from "satori";
import type { HeadlineDelta } from "../domain/lesson-meta";
import { sceneThumbnailSvg } from "../domain/og-scene";
import { PALETTES } from "../domain/tokens";
import { SITE } from "../site.config";

const P = PALETTES.dark;
const fontFile = (weight: 400 | 600) =>
  readFileSync(
    resolve(process.cwd(), `node_modules/@fontsource/ibm-plex-sans/files/ibm-plex-sans-latin-${weight}-normal.woff`),
  );

let fonts: { name: string; data: Buffer; weight: 400 | 600; style: "normal" }[] | null = null;
function loadFonts() {
  fonts ??= [
    { name: "Plex", data: fontFile(400), weight: 400, style: "normal" },
    { name: "Plex", data: fontFile(600), weight: 600, style: "normal" },
  ];
  return fonts;
}

const dataUri = (svg: string) => `data:image/svg+xml;base64,${Buffer.from(svg).toString("base64")}`;

const MARK_SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><path d="M3 26h7v-7h7v-7h7V6" fill="none" stroke="${P.text}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><circle cx="10" cy="26" r="2.2" fill="${P.bg}" stroke="${P.text}" stroke-width="1.5"/><circle cx="17" cy="19" r="2.2" fill="${P.bg}" stroke="${P.text}" stroke-width="1.5"/><circle cx="24" cy="12" r="2.2" fill="${P.bg}" stroke="${P.text}" stroke-width="1.5"/><circle cx="24" cy="6" r="3.4" fill="${P.accent}"/></svg>`;

const clip = (text: string, max: number) => (text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`);

export interface OgCard {
  readonly eyebrow: string | null;
  readonly title: string;
  readonly summary: string;
  readonly deltas: readonly HeadlineDelta[];
  readonly scene: Scene;
  readonly layout: Layout;
  readonly placeholder: boolean;
}

function Card({ card }: { card: OgCard }) {
  const thumb = sceneThumbnailSvg(card.scene, card.layout, P);
  const ratio = (card.layout.rows * 120 + 48) / (card.layout.cols * 200 + 48);
  const thumbW = 440;
  const thumbH = Math.min(420, Math.round(thumbW * ratio));
  return (
    <div
      style={{
        width: 1200,
        height: 630,
        display: "flex",
        background: P.bg,
        color: P.text,
        fontFamily: "Plex",
        padding: 64,
        gap: 48,
      }}
    >
      <div style={{ display: "flex", flexDirection: "column", flex: 1, minWidth: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <img src={dataUri(MARK_SVG)} width={40} height={40} alt="" />
          <div style={{ display: "flex", fontSize: 26 }}>
            <span style={{ fontWeight: 600 }}>{SITE.wordmark.lead}</span>
            <span style={{ color: P["text-muted"] }}>{SITE.wordmark.tail}</span>
          </div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", marginTop: "auto", gap: 18 }}>
          <div style={{ display: "flex", gap: 14, alignItems: "center" }}>
            {card.eyebrow && (
              <span style={{ color: P["accent-text"], fontSize: 22, letterSpacing: 3, fontWeight: 600 }}>
                {card.eyebrow.toUpperCase()}
              </span>
            )}
            {card.placeholder && (
              <span
                style={{
                  color: P.warning,
                  background: P["warning-tint"],
                  border: `1px solid ${P.warning}`,
                  borderRadius: 6,
                  padding: "2px 10px",
                  fontSize: 16,
                  letterSpacing: 2,
                  fontWeight: 600,
                }}
              >
                ILLUSTRATIVE NUMBERS
              </span>
            )}
          </div>
          <div
            style={{ fontSize: card.title.length > 48 ? 48 : 56, fontWeight: 600, lineHeight: 1.1, letterSpacing: -1 }}
          >
            {clip(card.title, 90)}
          </div>
          <div style={{ fontSize: 24, lineHeight: 1.4, color: P["text-muted"] }}>{clip(card.summary, 150)}</div>
        </div>
        {card.deltas.length > 0 && (
          <div style={{ display: "flex", gap: 28, marginTop: 30 }}>
            {card.deltas.map((d) => (
              <div key={d.metric.id} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                <span style={{ fontSize: 16, color: P["text-subtle"], letterSpacing: 2 }}>{d.label.toUpperCase()}</span>
                <span style={{ fontSize: 30, fontWeight: 600 }}>
                  {d.from} → {d.to}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
      <div style={{ display: "flex", alignItems: "center" }}>
        <div
          style={{
            display: "flex",
            padding: 16,
            background: P["surface-sunken"],
            border: `1px solid ${P.border}`,
            borderRadius: 16,
          }}
        >
          <img src={dataUri(thumb)} width={thumbW} height={thumbH} alt="" />
        </div>
      </div>
    </div>
  );
}

export async function renderOgPng(card: OgCard): Promise<Uint8Array> {
  const svg = await satori(<Card card={card} />, { width: 1200, height: 630, fonts: loadFonts() });
  return new Resvg(svg, { fitTo: { mode: "width", value: 1200 } }).render().asPng();
}

export function renderTouchIcon(): Uint8Array {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="180" height="180" viewBox="0 0 180 180"><rect width="180" height="180" fill="${P.bg}"/><g transform="translate(26 26) scale(4)">${MARK_SVG.replace(/^<svg[^>]*>|<\/svg>$/g, "")}</g></svg>`;
  return new Resvg(svg, { fitTo: { mode: "width", value: 180 } }).render().asPng();
}
