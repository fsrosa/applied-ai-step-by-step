import { estimateTextWidth } from "../../domain/label-fit";
import type { GroupFrame } from "../../domain/transition-plan";

const TAB_FONT = 10;

export function GroupBox({ frame }: { frame: GroupFrame }) {
  const { rect, data } = frame;
  const label = data.label.toUpperCase();
  const tabW = estimateTextWidth(label, TAB_FONT, "mono") * 1.08 + 14;
  return (
    <g className="dg-group" opacity={frame.opacity}>
      <rect className="dg-group__box" x={rect.x} y={rect.y} width={rect.w} height={rect.h} rx={10} />
      <rect className="dg-group__tab" x={rect.x + 12} y={rect.y - 9} width={tabW} height={18} rx={4} />
      <text className="dg-group__label" x={rect.x + 19} y={rect.y + 3.5}>
        {label}
      </text>
    </g>
  );
}
