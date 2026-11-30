import { parseInline, type InlineNode } from "../../domain/markdown";

function Token({ node }: { node: InlineNode }) {
  switch (node.type) {
    case "text":
      return <>{node.text}</>;
    case "code":
      return <code>{node.text}</code>;
    case "strong":
      return <strong>{node.text}</strong>;
    case "em":
      return <em>{node.text}</em>;
    case "link":
      return (
        <a href={node.href} target="_blank" rel="noopener noreferrer">
          {node.text}
          <span className="visually-hidden"> (opens in a new tab)</span>
        </a>
      );
  }
}

/** Contract §2.7 inline Markdown rendered as React text nodes (never as HTML). */
export function Inline({ text }: { text: string }) {
  return (
    <>
      {parseInline(text).map((n, i) => (
        <Token key={i} node={n} />
      ))}
    </>
  );
}
