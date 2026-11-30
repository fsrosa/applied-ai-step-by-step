import { useEffect, useId, useRef, useState } from "react";
import type { ChipModel } from "../../domain/metrics";
import type { ShownMetric } from "../../player/useMetricTween";
import { UiIcon } from "../UiIcon";

const GLYPH = { up: "▲", down: "▼", none: "=" } as const;

export function MetricChip({ chip, shown, runId }: { chip: ChipModel; shown: ShownMetric; runId: number }) {
  const tipId = useId();
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLLIElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const cls = chip.delta ? `chip--${chip.delta.classification}` : "chip--none";
  const m = chip.measurement;
  return (
    <li ref={rootRef} className={`chip ${cls}${open ? " is-open" : ""}`} data-metric={chip.id}>
      {shown.changed && <span key={runId} className="chip__flash" aria-hidden="true" />}
      <div className="chip__head">
        <span className="chip__label" aria-hidden="true">
          {chip.label}
        </span>
        <button
          type="button"
          className="chip__info"
          aria-describedby={tipId}
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          <UiIcon name="info" size={14} />
          <span className="visually-hidden">About {chip.label}</span>
        </button>
      </div>
      <span className="visually-hidden" data-sr-text="">
        {chip.srText}
      </span>
      <span className="chip__value" aria-hidden="true">
        {shown.display}
      </span>
      <span className="chip__delta" aria-hidden="true">
        {chip.delta && chip.deltaDisplay ? (
          <>
            <span className="chip__glyph">{GLYPH[chip.delta.direction]}</span>
            <span className="chip__dvalue">{chip.deltaDisplay}</span>
            <span className="chip__class">{chip.delta.classification}</span>
          </>
        ) : (
          <span className="chip__dnone">—</span>
        )}
      </span>
      <div id={tipId} role="tooltip" className="chip__tip">
        <p>{chip.description}</p>
        <p className="chip__tip-meta">
          {chip.better === "up" ? "Higher is better ▲" : "Lower is better ▼"}
          {m && (
            <>
              {" · "}
              <code>{m.variant}</code>, n = {m.sample_size.toLocaleString("en-US")}
            </>
          )}
        </p>
      </div>
    </li>
  );
}

export function MetricHud({
  chips,
  shown,
  runId,
}: {
  chips: readonly ChipModel[];
  shown: readonly ShownMetric[];
  runId: number;
}) {
  if (chips.length === 0) return null;
  return (
    <section className="hud" aria-label="Metrics for this step">
      <ul className="hud__list">
        {chips.map((c, i) => (
          <MetricChip key={c.id} chip={c} shown={shown[i] ?? { display: c.display, changed: false }} runId={runId} />
        ))}
      </ul>
    </section>
  );
}
