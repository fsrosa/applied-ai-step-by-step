/**
 * Restricted inline Markdown (contract spec §2.7), the TypeScript twin of
 * `lesson_contract.markdown.parse_inline`. Golden set: `contract/fixtures/markdown-vectors.json`.
 *
 * Flat tokens `text | code | strong | em | link`, no nesting. Scan left to right; first match wins:
 * backslash escapes of `` \ ` * [ ] ( ) ``; code spans (verbatim); `**strong**`; `*em*`
 * (opener followed by non-whitespace, closer preceded by non-whitespace); `[text](https://…)`.
 * Unmatched markers stay literal. Output is rendered as text nodes only, never as HTML.
 */

export type InlineNode =
  | { readonly type: "text" | "code" | "strong" | "em"; readonly text: string }
  | { readonly type: "link"; readonly text: string; readonly href: string };

const WHITESPACE = new Set([" ", "\t", "\n", "\r"]);
const ESCAPABLE = new Set(["\\", "`", "*", "[", "]", "(", ")"]);
const LINK_SCHEME = "https://";

const isWhitespace = (c: string | undefined) => c !== undefined && WHITESPACE.has(c);
const isEscape = (src: string, k: number) => src[k] === "\\" && ESCAPABLE.has(src[k + 1] ?? "");

function delimited(src: string, start: number, delimiter: string): [string, number] | null {
  if (start >= src.length || isWhitespace(src[start])) return null;
  let content = "";
  let k = start;
  while (k < src.length) {
    if (isEscape(src, k)) {
      content += src[k + 1];
      k += 2;
    } else if (k > start && src.startsWith(delimiter, k) && !isWhitespace(src[k - 1])) {
      return [content, k + delimiter.length];
    } else {
      content += src[k];
      k += 1;
    }
  }
  return null;
}

function linkAt(src: string, start: number): [InlineNode, number] | null {
  let text = "";
  let k = start + 1;
  let closed = false;
  while (k < src.length) {
    const c = src[k];
    if (isEscape(src, k)) {
      text += src[k + 1];
      k += 2;
    } else if (c === "[") {
      return null;
    } else if (c === "]") {
      closed = true;
      break;
    } else {
      text += c;
      k += 1;
    }
  }
  if (!closed || text === "" || src[k + 1] !== "(") return null;
  const close = src.indexOf(")", k + 2);
  if (close === -1) return null;
  const href = src.slice(k + 2, close);
  if (!href.startsWith(LINK_SCHEME) || href.length === LINK_SCHEME.length) return null;
  if ([...href].some((ch) => WHITESPACE.has(ch))) return null;
  return [{ type: "link", text, href }, close + 1];
}

export function parseInline(src: string): InlineNode[] {
  const tokens: InlineNode[] = [];
  let literal = "";
  const emit = (token: InlineNode) => {
    if (literal) {
      tokens.push({ type: "text", text: literal });
      literal = "";
    }
    tokens.push(token);
  };

  let i = 0;
  while (i < src.length) {
    const c = src[i] as string;
    if (isEscape(src, i)) {
      literal += src[i + 1];
      i += 2;
    } else if (c === "`") {
      const close = src.indexOf("`", i + 1);
      if (close > i + 1) {
        emit({ type: "code", text: src.slice(i + 1, close) });
        i = close + 1;
      } else {
        literal += c;
        i += 1;
      }
    } else if (src.startsWith("**", i)) {
      const span = delimited(src, i + 2, "**");
      if (span) {
        emit({ type: "strong", text: span[0] });
        i = span[1];
      } else {
        literal += "**";
        i += 2;
      }
    } else if (c === "*") {
      const span = delimited(src, i + 1, "*");
      if (span) {
        emit({ type: "em", text: span[0] });
        i = span[1];
      } else {
        literal += c;
        i += 1;
      }
    } else {
      const found = c === "[" ? linkAt(src, i) : null;
      if (found) {
        emit(found[0]);
        i = found[1];
      } else {
        literal += c;
        i += 1;
      }
    }
  }
  if (literal) tokens.push({ type: "text", text: literal });
  return tokens;
}

/** Plain text of a Markdown string (markers removed), for descriptions and transcripts. */
export function plainText(src: string): string {
  return parseInline(src)
    .map((t) => t.text)
    .join("");
}
