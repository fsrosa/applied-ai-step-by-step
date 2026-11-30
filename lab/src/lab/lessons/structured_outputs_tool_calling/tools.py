"""Tool sets, the stub executor and the shortlist ranking (pure, seeded)."""

from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Mapping, Sequence

from lab.lessons.structured_outputs_tool_calling.dataset import BfclSample, Function, check_mangling

TOOLSET_SEED = 20261130
STUB_RESULT = json.dumps(
    {"status": "stub", "note": "BFCL simple/multiple functions are not executable"}
)


def distractors(sample: BfclSample, pool: Sequence[Function], k: int, seed: int) -> list[Function]:
    """`k` functions from other questions, seeded per sample; a prefix of the same seeded
    permutation, so the set for a smaller `k` is always inside the set for a larger one."""
    own = {f.name for f in sample.functions}
    candidates = sorted((f for f in pool if f.name not in own), key=lambda f: f.name)
    random.Random(f"{seed}:{sample.id}").shuffle(candidates)
    return candidates[: max(k, 0)]


def tool_set(sample: BfclSample, pool: Sequence[Function], size: int) -> list[Function]:
    """The sample's own functions padded with distractors to `size`, in a seeded order.

    Own functions are resolved through `pool` by name so their `embedding_text` matches the
    vectors `prepare` cached (the pool keeps the first definition of each name).
    """
    by_name = {f.name: f for f in pool}
    own = [by_name.get(f.name, f) for f in sample.functions]
    tools = own + distractors(sample, pool, size - len(own), TOOLSET_SEED)
    random.Random(f"{TOOLSET_SEED}:order:{sample.id}:{size}").shuffle(tools)
    check_mangling(f.name for f in tools)
    return tools


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = math.fsum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(math.fsum(x * x for x in a)) * math.sqrt(math.fsum(y * y for y in b))
    return dot / norm if norm else 0.0


def shortlist(
    query: Sequence[float],
    tools: Sequence[Function],
    vectors: Mapping[str, Sequence[float]],
    k: int,
) -> list[Function]:
    """Top `k` tools by cosine between the question and `name: description` embeddings; ties
    break by name so the ranking is deterministic."""
    scored = [(-_cosine(query, vectors[text_key(f.embedding_text)]), f.name, f) for f in tools]
    return [f for _, _, f in sorted(scored, key=lambda t: (t[0], t[1]))[:k]]
