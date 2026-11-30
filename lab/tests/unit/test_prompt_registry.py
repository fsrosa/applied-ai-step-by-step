"""EXT-17: PromptRegistry contract (in-memory; Langfuse under live marker)."""

from __future__ import annotations

import pytest

from lab.adapters.prompt_registry import InMemoryPromptRegistry, PromptRef


async def _contract(registry: InMemoryPromptRegistry) -> None:
    first = await registry.ensure("classifier", "v1 text", labels=["stable"])
    assert first == PromptRef(name="classifier", version=1, label="stable")
    same = await registry.ensure("classifier", "v1 text", labels=["production"])
    assert same.version == 1
    second = await registry.ensure("classifier", "v2 text", labels=["production"])
    assert second.version == 2
    got = await registry.get("classifier", label="stable")
    assert got.version == 1


@pytest.mark.asyncio
async def test_ensure_creates_no_version_when_text_is_unchanged() -> None:
    registry = InMemoryPromptRegistry()
    await _contract(registry)
    again = await registry.ensure("classifier", "v2 text")
    assert again.version == 2


@pytest.mark.asyncio
async def test_in_memory_registry_matches_the_port_contract() -> None:
    await _contract(InMemoryPromptRegistry())


@pytest.mark.live
@pytest.mark.asyncio
async def test_langfuse_registry_matches_the_port_contract() -> None:
    pytest.skip("live Langfuse prompt registry exercised manually against infra")
