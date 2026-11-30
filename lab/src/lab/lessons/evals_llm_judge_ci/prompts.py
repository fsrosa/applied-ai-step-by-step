"""The system under test: a news summarizer, before and after the "engaging" rewrite."""

from __future__ import annotations

PROMPT_V1 = "Summarize the article in at most 3 sentences. Use only facts stated in the article."

PROMPT_V2 = (
    "Write an engaging 3-sentence summary of the article for a newsletter. Add brief background"
    " so readers understand why it matters."
)

PROMPTS = {"v1": PROMPT_V1, "v2": PROMPT_V2}
