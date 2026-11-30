import type { Lesson } from "@contract/lesson";
import { chapterSegments, type PlayerAction } from "../../domain/player";
import { UiIcon } from "../UiIcon";

export interface StepperProps {
  readonly lesson: Lesson;
  readonly index: number;
  readonly dispatch: (action: PlayerAction) => void;
}

/** The ruler: chapter segments above, one tick per step (design.md §7). */
export function Stepper({ lesson, index, dispatch }: StepperProps) {
  const n = lesson.steps.length;
  const segments = chapterSegments(lesson);
  return (
    <nav className="ruler" aria-label="Lesson steps" style={{ ["--steps" as string]: n }}>
      <button
        type="button"
        className="ruler__nav"
        onClick={() => dispatch({ type: "prev" })}
        disabled={index === 0}
        aria-keyshortcuts="ArrowLeft"
      >
        <UiIcon name="prev" />
        <span className="visually-hidden">Previous step</span>
      </button>
      <div className="ruler__track">
        <div className="ruler__chapters" aria-hidden="true">
          {segments.map((s) => (
            <span
              key={s.start}
              className={`ruler__chapter${index >= s.start && index <= s.end ? " is-current" : ""}`}
              style={{ gridColumn: `${s.start + 1} / ${s.end + 2}` }}
            >
              {s.label}
            </span>
          ))}
        </div>
        <ol className="ruler__steps">
          {lesson.steps.map((s, i) => {
            const state = i < index ? "past" : i === index ? "current" : "future";
            return (
              <li key={s.id} className={`ruler__step is-${state}`}>
                <button
                  type="button"
                  className="ruler__btn"
                  aria-current={i === index ? "step" : undefined}
                  aria-label={`Step ${i + 1} of ${n}: ${s.title}`}
                  title={s.title}
                  onClick={() => dispatch({ type: "go", index: i, source: "user" })}
                >
                  <span className="ruler__tick" aria-hidden="true" />
                  <span className="ruler__num" aria-hidden="true">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span className="ruler__short" aria-hidden="true">
                    {s.short}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      <button
        type="button"
        className="ruler__nav"
        onClick={() => dispatch({ type: "next" })}
        disabled={index === n - 1}
        aria-keyshortcuts="ArrowRight"
      >
        <UiIcon name="next" />
        <span className="visually-hidden">Next step</span>
      </button>
    </nav>
  );
}
