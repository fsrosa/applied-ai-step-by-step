import type { FlowKind } from "@contract/lesson";
import { KIND_LABEL } from "./SequenceList";

export function KindSwatch({ kind }: { kind: FlowKind }) {
  return (
    <svg className={`swatch swatch--${kind}`} width="12" height="12" viewBox="-6 -6 12 12" aria-hidden="true">
      {kind === "response" ? (
        <rect x={-3.2} y={-3.2} width={6.4} height={6.4} transform="rotate(45)" />
      ) : (
        <circle r={kind === "event" ? 3.6 : 4} />
      )}
    </svg>
  );
}

/** Legend for the flow kinds present in the step (shape + colour + word). */
export function FlowLegend({ kinds }: { kinds: readonly FlowKind[] }) {
  if (kinds.length === 0) return null;
  return (
    <ul className="legend" aria-label="Message kinds">
      {kinds.map((k) => (
        <li key={k}>
          <KindSwatch kind={k} />
          {KIND_LABEL[k]}
        </li>
      ))}
    </ul>
  );
}
