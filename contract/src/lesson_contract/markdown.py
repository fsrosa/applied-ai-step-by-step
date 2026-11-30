"""Restricted inline Markdown (spec §2.7): the reference tokenizer.

The site implements the same grammar in TypeScript; `contract/fixtures/markdown-vectors.json`
is the shared golden set. Output is a flat token list: nothing nests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

type TokenType = Literal["text", "code", "strong", "em", "link"]

WHITESPACE = frozenset(" \t\n\r")
ESCAPABLE = frozenset("\\`*[]()")
LINK_SCHEME = "https://"


@dataclass(frozen=True)
class Token:
    type: TokenType
    text: str
    href: str | None = None

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"type": self.type, "text": self.text}
        if self.href is not None:
            out["href"] = self.href
        return out


def parse_inline(src: str) -> list[Token]:
    tokens: list[Token] = []
    literal: list[str] = []

    def emit(token: Token) -> None:
        if literal:
            tokens.append(Token("text", "".join(literal)))
            literal.clear()
        tokens.append(token)

    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == "\\" and i + 1 < n and src[i + 1] in ESCAPABLE:
            literal.append(src[i + 1])
            i += 2
        elif c == "`":
            close = src.find("`", i + 1)
            if close > i + 1:
                emit(Token("code", src[i + 1 : close]))
                i = close + 1
            else:
                literal.append(c)
                i += 1
        elif src.startswith("**", i):
            span = _delimited(src, i + 2, "**")
            if span is None:
                literal.append("**")
                i += 2
            else:
                emit(Token("strong", span[0]))
                i = span[1]
        elif c == "*":
            span = _delimited(src, i + 1, "*")
            if span is None:
                literal.append(c)
                i += 1
            else:
                emit(Token("em", span[0]))
                i = span[1]
        elif c == "[" and (link := _link(src, i)) is not None:
            emit(link[0])
            i = link[1]
        else:
            literal.append(c)
            i += 1
    if literal:
        tokens.append(Token("text", "".join(literal)))
    return tokens


def _delimited(src: str, start: int, delimiter: str) -> tuple[str, int] | None:
    """Content up to the first unescaped `delimiter` preceded by non-whitespace.

    The opener must be followed by non-whitespace. Returns (unescaped content, index after closer).
    """
    if start >= len(src) or src[start] in WHITESPACE:
        return None
    content: list[str] = []
    k = start
    while k < len(src):
        if src[k] == "\\" and k + 1 < len(src) and src[k + 1] in ESCAPABLE:
            content.append(src[k + 1])
            k += 2
        elif k > start and src.startswith(delimiter, k) and src[k - 1] not in WHITESPACE:
            return "".join(content), k + len(delimiter)
        else:
            content.append(src[k])
            k += 1
    return None


def _link(src: str, start: int) -> tuple[Token, int] | None:
    """`[text](https://…)`: plain text (escapes allowed, no `[`), href up to the first `)`."""
    text: list[str] = []
    k = start + 1
    while k < len(src):
        c = src[k]
        if c == "\\" and k + 1 < len(src) and src[k + 1] in ESCAPABLE:
            text.append(src[k + 1])
            k += 2
        elif c == "[":
            return None
        elif c == "]":
            break
        else:
            text.append(c)
            k += 1
    else:
        return None
    if not text or not src.startswith("(", k + 1):
        return None
    close = src.find(")", k + 2)
    if close == -1:
        return None
    href = src[k + 2 : close]
    if not href.startswith(LINK_SCHEME) or len(href) == len(LINK_SCHEME):
        return None
    if any(ch in WHITESPACE for ch in href):
        return None
    return Token("link", "".join(text), href), close + 1
