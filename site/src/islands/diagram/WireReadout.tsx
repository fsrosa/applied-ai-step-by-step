import type { Flow } from "@contract/lesson";
import { KindSwatch } from "./FlowLegend";
import { formatHop } from "./SequenceList";

/** Live payload readout for the flows on the wire (decorative; the Sequence list is the text equivalent). */
export function WireReadout({ flows, idle }: { flows: readonly Flow[]; idle: boolean }) {
  return (
    <div className={`wire${idle ? " is-idle" : ""}`} aria-hidden="true">
      <span className="wire__eyebrow">Wire</span>
      {flows.length === 0 ? (
        <span className="wire__empty">quiet</span>
      ) : (
        flows.slice(0, 2).map((f) => (
          <span key={f.id} className="wire__item">
            <KindSwatch kind={f.kind} />
            <span className="wire__text">
              {f.label ?? f.kind}
              {f.payload && <span className="wire__payload"> {f.payload}</span>}
            </span>
            {f.duration_ms !== null && <span className="wire__ms">{formatHop(f.duration_ms)}</span>}
          </span>
        ))
      )}
    </div>
  );
}
