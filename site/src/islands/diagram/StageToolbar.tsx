import { UiIcon } from "../UiIcon";

export interface StageToolbarProps {
  readonly paused: boolean;
  readonly reducedMotion: boolean;
  readonly textView: boolean;
  readonly textViewId: string;
  readonly onReplay: () => void;
  readonly onTogglePause: () => void;
  readonly onToggleText: () => void;
  readonly onExpand: () => void;
  readonly onHelp: () => void;
}

export function StageToolbar(p: StageToolbarProps) {
  return (
    <div className="toolbar" role="toolbar" aria-label="Diagram controls">
      <button type="button" className="tool" onClick={p.onReplay} aria-keyshortcuts="R" title="Replay step (R)">
        <UiIcon name="replay" />
        <span className="tool__label">Replay</span>
      </button>
      <button
        type="button"
        className="tool"
        onClick={p.onTogglePause}
        aria-pressed={p.paused}
        aria-keyshortcuts="P"
        disabled={p.reducedMotion}
        title={p.reducedMotion ? "Animation is off (reduced motion)" : p.paused ? "Play (P)" : "Pause (P)"}
      >
        <UiIcon name={p.paused ? "play" : "pause"} />
        <span className="tool__label">{p.paused ? "Play" : "Pause"}</span>
      </button>
      <button
        type="button"
        className="tool"
        onClick={p.onToggleText}
        aria-expanded={p.textView}
        aria-controls={p.textViewId}
        title="Text view of the diagram"
      >
        <UiIcon name="text" />
        <span className="tool__label">Text view</span>
      </button>
      <button type="button" className="tool tool--icon" onClick={p.onExpand} title="Expand diagram">
        <UiIcon name="expand" />
        <span className="visually-hidden">Expand diagram</span>
      </button>
      <button
        type="button"
        className="tool tool--icon tool--help"
        onClick={p.onHelp}
        aria-keyshortcuts="?"
        title="Keyboard shortcuts (?)"
      >
        <UiIcon name="keyboard" />
        <span className="visually-hidden">Keyboard shortcuts</span>
      </button>
    </div>
  );
}
