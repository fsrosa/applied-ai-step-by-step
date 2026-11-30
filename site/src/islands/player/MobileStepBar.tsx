import type { PlayerAction } from "../../domain/player";
import { UiIcon } from "../UiIcon";

export function MobileStepBar({
  index,
  count,
  dispatch,
}: {
  index: number;
  count: number;
  dispatch: (a: PlayerAction) => void;
}) {
  return (
    <div className="stepbar" role="group" aria-label="Step navigation">
      <button type="button" className="stepbar__btn" onClick={() => dispatch({ type: "prev" })} disabled={index === 0}>
        <UiIcon name="prev" size={18} />
        Back
      </button>
      <span className="stepbar__count">
        <span className="visually-hidden">Step </span>
        {index + 1} <span aria-hidden="true">/</span>
        <span className="visually-hidden"> of </span> {count}
      </span>
      <button
        type="button"
        className="stepbar__btn stepbar__btn--next"
        onClick={() => dispatch({ type: "next" })}
        disabled={index === count - 1}
      >
        Next
        <UiIcon name="next" size={18} />
      </button>
    </div>
  );
}
