import type { Callout as CalloutData, Change, CodeSnippet, Lesson, Step } from "@contract/lesson";
import { useState } from "react";
import type { NavEntry } from "../../domain/catalog-nav";
import { CHAPTER_LABEL } from "../../domain/player";
import { SITE } from "../../site.config";
import { UiIcon } from "../UiIcon";
import { Inline } from "./Inline";

const CALLOUT_LABEL: Record<CalloutData["kind"], string> = { insight: "Insight", tip: "Tip", warning: "Warning" };
const CHANGE_GLYPH: Record<Change["op"], string> = { add: "+", remove: "−", update: "~" };
const CHANGE_LABEL: Record<Change["op"], string> = { add: "Added", remove: "Removed", update: "Changed" };
const LANG_LABEL: Record<CodeSnippet["language"], string> = {
  python: "Python",
  typescript: "TypeScript",
  json: "JSON",
  yaml: "YAML",
  bash: "Bash",
  sql: "SQL",
  text: "Text",
};

export function Callout({ callout }: { callout: CalloutData }) {
  return (
    <aside className={`callout callout--${callout.kind}`} aria-label={CALLOUT_LABEL[callout.kind]}>
      <p className="eyebrow callout__eyebrow">{CALLOUT_LABEL[callout.kind]}</p>
      <p className="callout__text">
        <Inline text={callout.text} />
      </p>
    </aside>
  );
}

export function ChangesList({ changes }: { changes: readonly Change[] }) {
  return (
    <section className="changes" aria-labelledby="changes-title">
      <h3 id="changes-title" className="eyebrow">
        What changed
      </h3>
      <ul>
        {changes.map((c, i) => (
          <li key={i} className={`change change--${c.op}`}>
            <span className="change__op" aria-hidden="true">
              {CHANGE_GLYPH[c.op]}
            </span>
            <span className="visually-hidden">{CHANGE_LABEL[c.op]}: </span>
            <span>
              <Inline text={c.text} />
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function CodeBlock({ code, html }: { code: CodeSnippet; html: string | undefined }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code.source);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      setCopied(false);
    }
  };
  return (
    <figure className="code">
      <figcaption className="code__bar">
        <span className="code__caption">{code.caption ?? LANG_LABEL[code.language]}</span>
        <span className="code__lang">{LANG_LABEL[code.language]}</span>
        <button type="button" className="code__copy" onClick={copy}>
          <UiIcon name={copied ? "check" : "copy"} size={14} />
          <span className="visually-hidden">{copied ? "Copied" : "Copy code"}</span>
        </button>
      </figcaption>
      {html ? (
        <div className="code__body" dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        // Scrollable code must be reachable by keyboard (WCAG 2.1.1), as Shiki's own <pre> is.
        // eslint-disable-next-line jsx-a11y-x/no-noninteractive-tabindex
        <pre className="code__body" tabIndex={0}>
          <code>{code.source}</code>
        </pre>
      )}
    </figure>
  );
}

export function InProduction({ notes }: { notes: readonly string[] }) {
  return (
    <section className="field-notes" aria-labelledby="field-notes-title">
      <div className="field-notes__head">
        <h3 id="field-notes-title" className="eyebrow">
          In production
        </h3>
        <span className="initials" title={SITE.author.name}>
          {SITE.author.initials}
        </span>
      </div>
      <ul>
        {notes.map((n, i) => (
          <li key={i}>
            <Inline text={n} />
          </li>
        ))}
      </ul>
    </section>
  );
}

export function MeasurementLine({ step }: { step: Step }) {
  if (!step.measurement && !step.trace_url) return null;
  return (
    <p className="measure">
      {step.measurement && (
        <span>
          Measured on <code>{step.measurement.variant}</code>, n ={" "}
          {step.measurement.sample_size.toLocaleString("en-US")}
        </span>
      )}
      {step.trace_url && (
        <a href={step.trace_url} target="_blank" rel="noopener noreferrer" className="measure__trace">
          View trace
          <UiIcon name="external" size={13} />
          <span className="visually-hidden"> (opens in a new tab)</span>
        </a>
      )}
    </p>
  );
}

export interface GuidePanelProps {
  readonly lesson: Lesson;
  readonly index: number;
  readonly codeHtml: Readonly<Record<string, string>>;
  readonly nextLesson: NavEntry | null;
}

export function GuidePanel({ lesson, index, codeHtml, nextLesson }: GuidePanelProps) {
  const step = lesson.steps[index] ?? lesson.steps[0]!;
  const last = index === lesson.steps.length - 1;
  return (
    <article className="guide" aria-labelledby="guide-title">
      <p className="eyebrow guide__eyebrow">
        <span className="guide__count">
          Step {index + 1} / {lesson.steps.length}
        </span>
        <span aria-hidden="true"> · </span>
        <span className={`guide__chapter guide__chapter--${step.chapter}`}>{CHAPTER_LABEL[step.chapter]}</span>
      </p>
      <h2 id="guide-title" className="guide__title">
        {step.title}
      </h2>
      <div className="guide__body">
        {step.body.map((p, i) => (
          <p key={i}>
            <Inline text={p} />
          </p>
        ))}
      </div>
      {step.callout && <Callout callout={step.callout} />}
      {step.changes.length > 0 && <ChangesList changes={step.changes} />}
      {step.code && <CodeBlock code={step.code} html={codeHtml[step.id]} />}
      <MeasurementLine step={step} />
      {step.in_production.length > 0 && <InProduction notes={step.in_production} />}
      {last && nextLesson && (
        <a className="guide__next" href={nextLesson.href ?? undefined}>
          <span className="eyebrow">Next lesson</span>
          <span className="guide__next-title">
            {nextLesson.title}
            <UiIcon name="arrowRight" />
          </span>
        </a>
      )}
    </article>
  );
}
