"""Embed every BFCL function description once (selection-independent pool)."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lab.lesson_api import CallEstimate, PrepareContext
from lab.lessons.structured_outputs_tool_calling.dataset import (
    INFO,
    QUESTION_FILES,
    STRATA,
    Function,
    function_pool,
)
from lab.lessons.structured_outputs_tool_calling.tools import text_key

EMBED_BATCH = 64
# Spec §6: 957 * ~129 tokens ~ 123 k embedding tokens for the full pool.
POOL_TOKENS_ESTIMATE = 123_000


@dataclass(frozen=True)
class LessonResources:
    pool: tuple[Function, ...]
    embeddings: Mapping[str, tuple[float, ...]]  # sha256(text) -> vector


def _cache_path(artifacts: Path) -> Path:
    return artifacts / "tool_embeddings.json"


def _load_cache(path: Path) -> dict[str, list[float]]:
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    return data if isinstance(data, dict) else {}


def _save_cache(path: Path, cache: Mapping[str, Sequence[float]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({k: list(v) for k, v in cache.items()}))


async def prepare(pctx: PrepareContext, _samples: Sequence[object]) -> LessonResources:
    texts = [
        (await pctx.files.file(INFO, QUESTION_FILES[stratum])).read_text() for stratum in STRATA
    ]
    pool = function_pool(texts)
    embedder = pctx.embedder
    if embedder is None:
        raise RuntimeError("structured-outputs-tool-calling needs the 'embedder' role")
    path = _cache_path(pctx.artifacts.path("embeddings").parent)
    cache = _load_cache(path)
    missing: list[Function] = []
    for function in pool:
        if text_key(function.embedding_text) not in cache:
            missing.append(function)
    for start in range(0, len(missing), EMBED_BATCH):
        batch = missing[start : start + EMBED_BATCH]
        result = await embedder.embed([f.embedding_text for f in batch])
        for function, vector in zip(batch, result.vectors, strict=True):
            cache[text_key(function.embedding_text)] = list(vector)
    if missing:
        _save_cache(path, cache)
    embeddings = {key: tuple(vec) for key, vec in cache.items()}
    return LessonResources(pool=pool, embeddings=embeddings)


def prepare_estimate() -> Sequence[CallEstimate]:
    return [CallEstimate(POOL_TOKENS_ESTIMATE, 0, role="embedder")]
