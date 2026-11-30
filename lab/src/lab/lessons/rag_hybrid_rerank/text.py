"""BM25 tokenization and the rare-term rule (pure).

The shared `lab.retrieval.tokenize` (EXT-18) does not exist yet, so the tokenizer lives here.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence

TOKENIZER_VERSION = "1"

TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
RAW_TOKEN = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
IDENT = re.compile(r"\d|[A-Z].*[A-Z]")

STOPWORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    ]
)


def bm25_tokens(text: str) -> list[str]:
    """Lowercase tokens; digits and inner hyphens stay, so `IL-6` and `H3K27me3` are one token."""
    return [t for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


def document_frequencies(token_lists: Iterable[Sequence[str]]) -> dict[str, int]:
    df: Counter[str] = Counter()
    for tokens in token_lists:
        df.update(set(tokens))
    return dict(df)


def rare_terms(question: str, df: Mapping[str, int], max_df: int = 3) -> list[str]:
    """Identifier-shaped tokens (a digit or two capitals: gene symbols, drug codes, acronyms)
    found in at most `max_df` corpus documents. Hyphenated plain words (`pro-drug`) are not
    identifiers."""
    return [
        raw
        for raw in RAW_TOKEN.findall(question)
        if IDENT.search(raw) and df.get(raw.lower(), 0) <= max_df
    ]


def has_rare_term(question: str, df: Mapping[str, int], max_df: int = 3) -> bool:
    return bool(rare_terms(question, df, max_df))
