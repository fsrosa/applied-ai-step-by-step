import { LINK_LABEL_FONT, LINK_LABEL_HEIGHT } from "../../domain/geometry";
import { estimateTextWidth } from "../../domain/label-fit";
import type { LinkFrame } from "../../domain/transition-plan";
import type { DefIds } from "./Defs";

export function LinkPath({ frame, ids }: { frame: LinkFrame; ids: DefIds }) {
  const { from, to, data, drawn } = frame;
  if (frame.opacity <= 0 || drawn <= 0) return null;
  const end = { x: from.x + (to.x - from.x) * drawn, y: from.y + (to.y - from.y) * drawn };
  const marker = `url(#${data.style === "broken" ? ids.arrowError : ids.arrow})`;
  const done = drawn >= 1;
  return (
    <g className={`dg-link dg-link--${data.style}`} opacity={frame.opacity}>
      <g className="dg-link__body">
        <line
          className="dg-link__line"
          x1={from.x}
          y1={from.y}
          x2={end.x}
          y2={end.y}
          markerEnd={data.arrow !== "none" ? marker : undefined}
          markerStart={data.arrow === "both" && done ? marker : undefined}
        />
      </g>
    </g>
  );
}

/** Labels and broken-link marks, drawn above every line so crossings never hide them. */
export function LinkDecor({ frame }: { frame: LinkFrame }) {
  const { from, to, data } = frame;
  if (frame.opacity <= 0 || frame.drawn < 1) return null;
  if (!data.label && data.style !== "broken") return null;
  const mid = { x: (from.x + to.x) / 2, y: (from.y + to.y) / 2 };
  const broken = data.style === "broken";
  const labelY = broken ? mid.y - 18 : mid.y;
  const w = data.label ? estimateTextWidth(data.label, LINK_LABEL_FONT, "mono") + 12 : 0;
  return (
    <g className={`dg-link-decor dg-link-decor--${data.style}`} opacity={frame.opacity}>
      {broken && (
        <g className="dg-break" transform={`translate(${mid.x} ${mid.y})`}>
          <circle r={7} />
          <path d="M-3 -3 3 3M3 -3 -3 3" />
        </g>
      )}
      {data.label && (
        <g transform={`translate(${mid.x} ${labelY})`}>
          <rect
            className="dg-link__pill"
            x={-w / 2}
            y={-LINK_LABEL_HEIGHT / 2}
            width={w}
            height={LINK_LABEL_HEIGHT}
            rx={LINK_LABEL_HEIGHT / 2}
          />
          <text className="dg-link__label" textAnchor="middle" y={3.8}>
            {data.label}
          </text>
        </g>
      )}
    </g>
  );
}
