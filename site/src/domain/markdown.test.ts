import vectors from "../../../contract/fixtures/markdown-vectors.json";
import { exampleLesson } from "./__fixtures__/builders";
import { parseInline, plainText } from "./markdown";

describe("the contract's shared inline Markdown vectors", () => {
  for (const v of vectors as { case: string; input: string; tokens: unknown[] }[]) {
    it(v.case, () => {
      expect(parseInline(v.input)).toEqual(v.tokens);
    });
  }
});

describe("lesson text renders as the author wrote it", () => {
  it("a quoted question in italics", () => {
    expect(parseInline('A user asks *"Cheapest flight?"*.')).toEqual([
      { type: "text", text: "A user asks " },
      { type: "em", text: '"Cheapest flight?"' },
      { type: "text", text: "." },
    ]);
  });

  it("a bold number", () => {
    expect(parseInline("**12%** of responses")[0]).toEqual({ type: "strong", text: "12%" });
  });

  it("code with JSON inside stays verbatim", () => {
    expect(parseInline('`response_format={"type": "json_object"}`')).toEqual([
      { type: "code", text: 'response_format={"type": "json_object"}' },
    ]);
  });

  it("comparisons and arithmetic stay literal", () => {
    expect(parseInline("p95 < 2 s")).toEqual([{ type: "text", text: "p95 < 2 s" }]);
    expect(parseInline("2.5x and a * b")).toEqual([{ type: "text", text: "2.5x and a * b" }]);
  });

  it("non-https links stay literal", () => {
    expect(parseInline("[x](ftp://a.b)")).toEqual([{ type: "text", text: "[x](ftp://a.b)" }]);
  });

  it("an unclosed link bracket stays literal", () => {
    expect(parseInline("[never closed")).toEqual([{ type: "text", text: "[never closed" }]);
    expect(parseInline("[a](https://x.y")).toEqual([{ type: "text", text: "[a](https://x.y" }]);
  });

  it("raw HTML is only ever text", () => {
    expect(parseInline("<script>alert(1)</script>")).toEqual([{ type: "text", text: "<script>alert(1)</script>" }]);
  });

  it("every paragraph in the example lesson tokenizes to non-empty text", () => {
    for (const s of exampleLesson.steps) {
      for (const p of s.body) expect(plainText(p).length).toBeGreaterThan(0);
    }
  });

  it("plain text drops the markers", () => {
    expect(plainText("Parse failures **12%** with `strict=True`")).toBe("Parse failures 12% with strict=True");
  });
});
