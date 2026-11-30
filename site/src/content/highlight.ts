/**
 * Adapter: build-time syntax highlighting with Shiki. Colours are CSS variables
 * (`--shiki-token-*`, defined in global.css from Trace tokens), so theme switches need
 * no re-highlighting and no highlighter ships to the client.
 */
import type { Lesson } from "@contract/lesson";
import { createCssVariablesTheme, createHighlighter, type Highlighter } from "shiki";

const theme = createCssVariablesTheme({ name: "trace", variablePrefix: "--shiki-", fontStyle: true });
const LANGS = ["python", "typescript", "json", "yaml", "bash", "sql"] as const;

let highlighter: Promise<Highlighter> | null = null;

function getHighlighter(): Promise<Highlighter> {
  highlighter ??= createHighlighter({ themes: [theme], langs: [...LANGS] });
  return highlighter;
}

export async function highlightSteps(lesson: Lesson): Promise<Record<string, string>> {
  const hl = await getHighlighter();
  const out: Record<string, string> = {};
  for (const step of lesson.steps) {
    if (!step.code) continue;
    const lang = step.code.language === "text" ? "text" : step.code.language;
    out[step.id] = hl.codeToHtml(step.code.source, { lang, theme: "trace" });
  }
  return out;
}
