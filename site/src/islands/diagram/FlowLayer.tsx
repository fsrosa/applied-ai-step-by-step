import { estimateTextWidth } from "../../domain/label-fit";
import { type OrderMarker, type TokenFrame, tokenLabelOpacity } from "../../domain/flow-schedule";

function TokenShape({ t }: { t: TokenFrame }) {
  if (t.kind === "response")
    return <rect className="dg-token__shape" x={-3.6} y={-3.6} width={7.2} height={7.2} transform="rotate(45)" />;
  return <circle className="dg-token__shape" r={5} />;
}

function Token({ t }: { t: TokenFrame }) {
  const cls = `dg-token dg-token--${t.kind}`;
  if (t.phase === "arrive") {
    if (t.kind === "event") return null;
    const r = 6 + 10 * t.progress;
    return <circle className={`${cls} dg-ring`} cx={t.point.x} cy={t.point.y} r={r} opacity={1 - t.progress} />;
  }
  if (t.phase === "fail") {
    const s = 0.6 + 0.8 * t.progress;
    return (
      <g
        className={`${cls} dg-burst`}
        transform={`translate(${t.point.x} ${t.point.y}) scale(${s})`}
        opacity={1 - t.progress * 0.8}
      >
        <path d="M-6 -6 6 6M6 -6 -6 6" />
      </g>
    );
  }
  const label = t.label;
  const lw = label ? estimateTextWidth(label, 10, "mono") + 10 : 0;
  return (
    <g className={cls}>
      <line className="dg-token__tail" x1={t.tail.x} y1={t.tail.y} x2={t.point.x} y2={t.point.y} />
      <g transform={`translate(${t.point.x} ${t.point.y})`}>
        <TokenShape t={t} />
        {label && (
          <g className="dg-token__label" transform="translate(0 -12)" opacity={tokenLabelOpacity(t.progress)}>
            <rect x={-lw / 2} y={-8} width={lw} height={15} rx={3} />
            <text textAnchor="middle" y={3}>
              {label}
            </text>
          </g>
        )}
      </g>
    </g>
  );
}

const CIRCLED = ["①", "②", "③", "④", "⑤", "⑥", "⑦", "⑧", "⑨", "⑩"];
export const ordinalGlyph = (n: number) => CIRCLED[n - 1] ?? String(n);

function Marker({ m }: { m: OrderMarker }) {
  return (
    <g className={`dg-order dg-order--${m.kind}`} transform={`translate(${m.point.x} ${m.point.y})`}>
      <g transform={`rotate(${m.angle})`}>
        <path className="dg-order__dir" d="M11 -3.5 15 0 11 3.5" />
      </g>
      <circle r={8} />
      <text textAnchor="middle" y={3.6}>
        {m.ordinal}
      </text>
    </g>
  );
}

export function FlowLayer({ tokens, markers }: { tokens: readonly TokenFrame[]; markers: readonly OrderMarker[] }) {
  return (
    <g className="dg-flows">
      {markers.map((m) => (
        <Marker key={m.key} m={m} />
      ))}
      {tokens.map((t) => (
        <Token key={t.flowId} t={t} />
      ))}
    </g>
  );
}
