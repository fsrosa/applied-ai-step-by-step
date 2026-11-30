"""Judge templates. Their wording is versioned by the variant `version`: change one, bump it."""

from __future__ import annotations

from lab.lesson_api import JSON

# SummEval machine summaries are lowercased and tokenized ("sterling 's wife , -lrb- cnn -rrb-").
ARTIFACTS_NOTE = (
    "The summary may be lowercased and tokenized (spaces around punctuation, -lrb- and -rrb- for"
    " brackets). Ignore casing, spacing and tokenization artifacts; judge facts only."
)

NAIVE_PROMPT = (
    "Is this summary faithful to the article?\n"
    f"{ARTIFACTS_NOTE}\n\n"
    "Article:\n{article}\n\n"
    "Summary:\n{summary}\n\n"
    'Return {{"faithful": true or false}}.'
)

NAIVE_FORMAT: JSON = {
    "type": "json_schema",
    "json_schema": {
        "name": "verdict",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"faithful": {"type": "boolean"}},
            "required": ["faithful"],
            "additionalProperties": False,
        },
    },
}

# SummEval's own definition of consistency (Fabbri et al., 2021), stated as the criterion.
RUBRIC_CRITERIA = (
    "Consistency: the factual alignment between the summary (Actual Output) and the source"
    " article (Input). A factually consistent summary contains only statements that are entailed"
    " by the source. Penalize summaries that contain facts not supported by the source, even if"
    f" they may be true elsewhere. {ARTIFACTS_NOTE}"
)

RUBRIC_STEPS = [
    "List every fact the summary (Actual Output) states: who, what, numbers, dates, places.",
    "For each fact, check whether the source article (Input) states or directly entails it.",
    "Mark a fact unsupported if the article does not state it, even if it is plausible or true"
    " elsewhere; mark it a contradiction if the article says otherwise (wrong person, number,"
    " place or causal link).",
    "Ignore casing, spacing, tokenization artifacts, grammar and omissions; judge facts only.",
    "Score with the rubric.",
]

RUBRIC_BANDS: list[tuple[tuple[int, int], str]] = [
    ((0, 3), "The summary contradicts the article on at least one fact."),
    ((4, 7), "No contradiction, but at least one fact is not supported by the article."),
    ((8, 10), "Every fact in the summary is supported by the article."),
]

# Unfaithful iff the normalized G-Eval score is below the "every fact supported" band.
RUBRIC_PASS = 0.8
FAITHFULNESS_PASS = 1.0
