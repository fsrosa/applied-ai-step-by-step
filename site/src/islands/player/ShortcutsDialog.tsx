import type { RefObject } from "react";
import { UiIcon } from "../UiIcon";

const SHORTCUTS: readonly [string[], string][] = [
  [["→"], "Next step"],
  [["←"], "Previous step"],
  [["Home"], "First step"],
  [["End"], "Last step"],
  [["R"], "Replay this step"],
  [["P"], "Pause or play"],
  [["Space"], "Pause or play (when the diagram has focus)"],
  [["?"], "Show this list"],
];

export function ShortcutsDialog({ ref }: { ref: RefObject<HTMLDialogElement | null> }) {
  const close = () => ref.current?.close();
  return (
    <dialog ref={ref} className="sheet" aria-labelledby="shortcuts-title">
      <div className="sheet__bar">
        <h2 id="shortcuts-title" className="sheet__title">
          Keyboard shortcuts
        </h2>
        <button type="button" className="tool tool--icon" onClick={close}>
          <UiIcon name="close" />
          <span className="visually-hidden">Close</span>
        </button>
      </div>
      <dl className="keys">
        {SHORTCUTS.map(([keys, what]) => (
          <div key={what} className="keys__row">
            <dt>
              {keys.map((k) => (
                <kbd key={k}>{k}</kbd>
              ))}
            </dt>
            <dd>{what}</dd>
          </div>
        ))}
      </dl>
      <p className="sheet__note">Shortcuts are off while typing in a field or when a dialog is open.</p>
    </dialog>
  );
}
