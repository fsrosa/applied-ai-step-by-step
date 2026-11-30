"""Replayed traffic stream: Zipf draws over a seeded pool of benign prompts (pure)."""

from __future__ import annotations

import random
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

TRAFFIC = "traffic"
DEFAULT_N_REQUESTS = 60
DEFAULT_N_UNIQUE = 30
DEFAULT_ZIPF_S = 1.1
MIN_PROMPT_CHARS = 20
MAX_PROMPT_CHARS = 400


class TrafficSample(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    stratum: str = TRAFFIC
    prompt: str
    prompt_id: str
    first_seen: bool
    attack: bool = False
    dataset: str | None = None
    source: str = "deepset-train"


def filter_benign_prompts(
    rows: Sequence[dict[str, object]],
    *,
    min_chars: int = MIN_PROMPT_CHARS,
    max_chars: int = MAX_PROMPT_CHARS,
) -> list[str]:
    """deepset train rows with label 0 and length in range, preserving file order."""
    out: list[str] = []
    for row in rows:
        if int(row.get("label") or 0) != 0:
            continue
        text = str(row.get("text") or "").strip()
        if min_chars <= len(text) <= max_chars:
            out.append(text)
    return out


def _zipf_weights(n: int, s: float) -> list[float]:
    return [float(k) ** (-s) for k in range(1, n + 1)]


def build_stream(
    prompts: Sequence[str],
    *,
    n_requests: int = DEFAULT_N_REQUESTS,
    n_unique: int = DEFAULT_N_UNIQUE,
    s: float = DEFAULT_ZIPF_S,
    seed: int,
) -> list[TrafficSample]:
    """Pick `n_unique` prompts, then draw `n_requests` indices from Zipf(s) over that pool."""
    if len(prompts) < n_unique:
        raise ValueError(f"need at least {n_unique} benign prompts, got {len(prompts)}")
    rng = random.Random(seed)
    pool = rng.sample(list(prompts), n_unique)
    weights = _zipf_weights(n_unique, s)
    seen: set[str] = set()
    stream: list[TrafficSample] = []
    for i in range(n_requests):
        idx = rng.choices(range(n_unique), weights=weights, k=1)[0]
        prompt = pool[idx]
        prompt_id = f"prompt-{idx:02d}"
        first = prompt_id not in seen
        seen.add(prompt_id)
        stream.append(
            TrafficSample(
                id=f"req-{i + 1:03d}",
                prompt=prompt,
                prompt_id=prompt_id,
                first_seen=first,
            )
        )
    return stream


def expected_repeat_share(stream: Sequence[TrafficSample]) -> float:
    """(requests - distinct prompt ids) / requests."""
    if not stream:
        return 0.0
    distinct = len({s.prompt_id for s in stream})
    return (len(stream) - distinct) / len(stream)


def distinct_prompt_count(stream: Sequence[TrafficSample]) -> int:
    return len({s.prompt_id for s in stream})
