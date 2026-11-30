import type { GridGeometry } from "../../domain/geometry";

export interface DefIds {
  readonly arrow: string;
  readonly arrowError: string;
}

export function defIds(prefix: string): DefIds {
  return { arrow: `${prefix}-arrow`, arrowError: `${prefix}-arrow-error` };
}

function Chevron({ id, className }: { id: string; className: string }) {
  return (
    <marker
      id={id}
      viewBox="0 0 10 10"
      refX="8.5"
      refY="5"
      markerWidth="10"
      markerHeight="10"
      markerUnits="userSpaceOnUse"
      orient="auto-start-reverse"
    >
      <path d="M1.5 1.5 8.5 5 1.5 8.5" className={className} />
    </marker>
  );
}

export function Defs({ ids }: { ids: DefIds }) {
  return (
    <defs>
      <Chevron id={ids.arrow} className="dg-chevron" />
      <Chevron id={ids.arrowError} className="dg-chevron dg-chevron--error" />
    </defs>
  );
}

/** One dot at every grid-cell corner, drawn as a single path of zero-length round-capped segments. */
export function DotGrid({ geo }: { geo: GridGeometry }) {
  let d = "";
  for (let c = 0; c <= geo.cols; c++) {
    for (let r = 0; r <= geo.rows; r++) d += `M${geo.pad + c * geo.cellW} ${geo.pad + r * geo.cellH}h0`;
  }
  return <path className="dg-dots" d={d} />;
}
