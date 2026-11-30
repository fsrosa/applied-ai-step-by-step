"""prepare idempotence against InMemoryPromptRegistry."""

from __future__ import annotations

from pathlib import Path

import pytest

from lab.adapters.prompt_registry import InMemoryPromptRegistry
from lab.lessons.observability_langfuse.prepare import LessonResources, prepare
from lab.lessons.observability_langfuse.prompts import CLASSIFIER_NAME, DRAFTER_NAME
from lab.orchestration.context import ArtifactCache


class _StubPrepareContext:
    def __init__(self, registry: InMemoryPromptRegistry, tmp_path: Path) -> None:
        self.prompts = registry
        self.artifacts = ArtifactCache(directory=tmp_path / "artifacts")


@pytest.mark.asyncio
async def test_prepare_is_idempotent(tmp_path: Path) -> None:
    registry = InMemoryPromptRegistry()
    ctx = _StubPrepareContext(registry, tmp_path)
    first = await prepare(ctx, [])  # type: ignore[arg-type]
    assert isinstance(first, LessonResources)
    assert first.classifier_v1.version == 1
    assert first.classifier_v2.version == 2
    assert first.drafter_v1.version == 1
    assert first.classifier_v1.name == CLASSIFIER_NAME
    assert first.drafter_v1.name == DRAFTER_NAME

    second = await prepare(ctx, [])  # type: ignore[arg-type]
    assert second.classifier_v1.version == 1
    assert second.classifier_v2.version == 2
    assert second.drafter_v1.version == 1
    assert len(registry._versions[CLASSIFIER_NAME]) == 2
    assert len(registry._versions[DRAFTER_NAME]) == 1
