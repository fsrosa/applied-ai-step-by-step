import type { FlowKind } from "@contract/lesson";
import type { SequenceItem } from "../../domain/flow-schedule";
import { formatMetricValue } from "../../domain/metrics";
import { ordinalGlyph } from "./FlowLayer";

const DURATION = { format: "duration_ms", precision: 0, unit: null } as const;

export function formatHop(ms: number): string {
  return formatMetricValue({ ...DURATION, id: "hop", label: "", description: "", better: "down" }, ms);
}

export const KIND_LABEL: Record<FlowKind, string> = {
  request: "request",
  response: "response",
  event: "event",
  error: "error",
};

export function SequenceList({ items }: { items: readonly SequenceItem[] }) {
  if (items.length === 0) return <p className="seq-empty">No messages travel in this step.</p>;
  return (
    <ol className="seq">
      {items.map((item) => (
        <li key={item.id} className={`seq__item seq__item--${item.kind}`}>
          <span className="seq__ord" aria-hidden="true">
            {ordinalGlyph(item.ordinal)}
          </span>
          <span className="visually-hidden">Order {item.ordinal}: </span>
          <span className="seq__path">{item.pathLabels.join(" → ")}</span>
          <span className={`seq__kind seq__kind--${item.kind}`}>{KIND_LABEL[item.kind]}</span>
          {item.label && <span className="seq__label">{item.label}</span>}
          {item.payload && <code className="seq__payload">{item.payload}</code>}
          {item.durationMs !== null && <span className="seq__ms">{formatHop(item.durationMs)}</span>}
        </li>
      ))}
    </ol>
  );
}
