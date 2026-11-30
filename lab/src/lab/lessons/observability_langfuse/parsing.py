"""Classifier JSON → intent name. Pure."""

from __future__ import annotations

import json
from typing import Any

from lab.lessons.observability_langfuse.dataset import normalize_label


def parse_intent(raw: str) -> tuple[str | None, str | None, str | None]:
    """Return `(intent, reasoning, error)`. Unknown labels stay as the parsed string
    (scoring marks them wrong); malformed JSON returns an error."""
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        # Drop fence lines.
        body = "\n".join(line for line in lines if not line.strip().startswith("```")).strip()
        text = body or text
    try:
        payload: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, None, f"JSONDecodeError: {exc.msg}"
    if not isinstance(payload, dict):
        return None, None, "classifier output is not a JSON object"
    intent_raw = payload.get("intent")
    if not isinstance(intent_raw, str) or not intent_raw.strip():
        return None, None, "missing intent field"
    reasoning = payload.get("reasoning")
    reason = reasoning.strip() if isinstance(reasoning, str) else None
    return normalize_label(intent_raw), reason, None
