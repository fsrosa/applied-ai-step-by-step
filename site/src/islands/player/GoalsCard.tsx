import type { Lesson } from "@contract/lesson";
import { goalsReached, type PlayerAction } from "../../domain/player";
import { UiIcon } from "../UiIcon";
import { Inline } from "./Inline";

export function GoalsCard({
  lesson,
  index,
  dispatch,
}: {
  lesson: Lesson;
  index: number;
  dispatch: (a: PlayerAction) => void;
}) {
  if (lesson.goals.length === 0) return null;
  const reached = goalsReached(lesson, index);
  const doneCount = reached.filter(Boolean).length;
  return (
    <section className="goals" aria-labelledby="goals-title">
      <div className="goals__head">
        <h2 id="goals-title" className="eyebrow">
          You will learn
        </h2>
        <span className="goals__count">
          {doneCount} / {lesson.goals.length}
        </span>
      </div>
      <ol className="goals__list">
        {lesson.goals.map((g, i) => {
          const at = lesson.steps.findIndex((s) => s.id === g.step);
          const done = reached[i] ?? false;
          return (
            <li key={i} className={`goal${done ? " is-done" : ""}`}>
              <span className="goal__mark" aria-hidden="true">
                {done ? <UiIcon name="check" size={12} /> : null}
              </span>
              <span className="goal__text">
                <Inline text={g.text} />
                <span className="visually-hidden">{done ? " (covered)" : ""}</span>
              </span>
              {at !== -1 && (
                <button
                  type="button"
                  className="goal__go"
                  onClick={() => dispatch({ type: "go", index: at, source: "user" })}
                >
                  <span className="visually-hidden">{`Go to step ${at + 1}: ${lesson.steps[at]?.title ?? ""}. `}</span>
                  {String(at + 1).padStart(2, "0")}
                </button>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
