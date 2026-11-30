import { estimateTextWidth, fitLabel } from "../../domain/label-fit";
import { kindName } from "../../domain/scene-description";
import type { EntityFrame } from "../../domain/transition-plan";
import { ICONS } from "./icons";

const W = 168;
const H = 64;
const LABEL_X = -32;
const LABEL_MAX = W / 2 - 10 - LABEL_X;
const BADGE_FONT = 10;
const BADGE_H = 18;
const BADGE_GAP = 4;

function Badges({ badges }: { badges: EntityFrame["data"]["badges"] }) {
  const shown = badges.slice(0, 3).map((b) => {
    const fit = fitLabel(b.text, W - 8, BADGE_FONT, "mono");
    return { ...b, text: fit.text, w: estimateTextWidth(fit.text, BADGE_FONT, "mono") + 14 };
  });
  const total = shown.reduce((s, b) => s + b.w, 0) + BADGE_GAP * Math.max(0, shown.length - 1);
  let x = -total / 2;
  return (
    <g className="dg-badges">
      {shown.map((b, i) => {
        const at = x;
        x += b.w + BADGE_GAP;
        return (
          <g key={i} className={`dg-badge dg-badge--${b.tone}`} transform={`translate(${at} ${H / 2 + 6})`}>
            <rect width={b.w} height={BADGE_H} rx={BADGE_H / 2} />
            <text x={b.w / 2} y={12.4} textAnchor="middle">
              {b.text}
            </text>
          </g>
        );
      })}
    </g>
  );
}

function StatusGlyph({ status }: { status: EntityFrame["data"]["status"] }) {
  if (status !== "warning" && status !== "error") return null;
  return (
    <g className={`dg-glyph dg-glyph--${status}`} transform={`translate(${W / 2 - 2} ${-H / 2 + 2})`}>
      <circle r={9} />
      {status === "warning" ? <path d="M0 -4.6 4.4 3.2H-4.4z" /> : <path d="M-3.2 -3.2 3.2 3.2M3.2 -3.2 -3.2 3.2" />}
    </g>
  );
}

export interface EntityNodeProps {
  readonly frame: EntityFrame;
  readonly isNew: boolean;
  /** An error token just failed here: the card flashes its error stroke. */
  readonly hit: boolean;
}

export function EntityNode({ frame, isNew, hit }: EntityNodeProps) {
  const e = frame.data;
  const label = fitLabel(e.label, LABEL_MAX, 14, "sans");
  const sub = e.sublabel ? fitLabel(e.sublabel, LABEL_MAX, 11, "mono") : null;
  const icon = ICONS[e.kind];
  const { x, y } = frame.center;
  const transform =
    frame.scale === 1 ? `translate(${x} ${y})` : `translate(${x} ${y}) scale(${frame.scale.toFixed(4)})`;
  const title = [e.label, e.sublabel, kindName(e.kind)].filter(Boolean).join(" · ");
  return (
    <g
      className={`dg-node dg-node--${e.status}${hit ? " is-hit" : ""}`}
      transform={transform}
      opacity={frame.opacity}
      data-entity={e.id}
    >
      <title>{title}</title>
      <g className="dg-node__body">
        {e.status === "active" && (
          <rect className="dg-node__halo" x={-W / 2 - 4} y={-H / 2 - 4} width={W + 8} height={H + 8} rx={9} />
        )}
        <rect className="dg-node__card" x={-W / 2} y={-H / 2} width={W} height={H} rx={6} />
        <rect className="dg-node__tile" x={-W / 2 + 10} y={-16} width={32} height={32} rx={4} />
        <g className="dg-node__icon" transform={`translate(${-W / 2 + 16} -10) scale(${20 / 24})`}>
          <path d={icon.d} />
          {icon.fill && <path className="dg-node__icon-fill" d={icon.fill} />}
        </g>
        <text className="dg-node__label" x={LABEL_X} y={sub ? -2 : 5}>
          {label.text}
        </text>
        {sub && (
          <text className="dg-node__sub" x={LABEL_X} y={15}>
            {sub.text}
          </text>
        )}
        <StatusGlyph status={e.status} />
        {isNew && (
          <g className="dg-new" transform={`translate(${-W / 2} ${-H / 2 - 6})`}>
            <text>NEW</text>
          </g>
        )}
        {e.badges.length > 0 && <Badges badges={e.badges} />}
      </g>
    </g>
  );
}
