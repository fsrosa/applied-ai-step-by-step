"""Prompt registries: Langfuse SDK v5 and an in-memory fake (EXT-17)."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from lab.domain.types import Record

log = logging.getLogger(__name__)


class PromptRef(Record):
    name: str
    version: int
    label: str | None = None


@dataclass
class InMemoryPromptRegistry:
    """Idempotent fake: a new version only when the latest text differs."""

    _versions: dict[str, list[tuple[str, set[str]]]] = field(default_factory=dict)

    async def ensure(self, name: str, text: str, *, labels: Sequence[str] = ()) -> PromptRef:
        versions = self._versions.setdefault(name, [])
        label_set = set(labels)
        if versions and versions[-1][0] == text:
            versions[-1] = (text, versions[-1][1] | label_set)
            return PromptRef(name=name, version=len(versions), label=labels[0] if labels else None)
        versions.append((text, label_set))
        return PromptRef(name=name, version=len(versions), label=labels[0] if labels else None)

    async def get(self, name: str, *, label: str) -> PromptRef:
        versions = self._versions.get(name) or []
        for i in range(len(versions), 0, -1):
            _text, labels = versions[i - 1]
            if label in labels:
                return PromptRef(name=name, version=i, label=label)
        raise KeyError(f"prompt '{name}' has no version labelled '{label}'")


class LangfusePromptRegistry:
    """Langfuse SDK v5 `create_prompt` / `get_prompt` / `update_prompt`."""

    def __init__(
        self,
        client: object | None = None,
        *,
        public_key: str | None = None,
        secret_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        if client is not None:
            self._client = client
        else:
            from langfuse import Langfuse

            self._client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url)

    async def ensure(self, name: str, text: str, *, labels: Sequence[str] = ()) -> PromptRef:
        try:
            latest = self._client.get_prompt(name)  # type: ignore[attr-defined]
            latest_text = getattr(latest, "prompt", None)
            if latest_text is None and hasattr(latest, "get_langchain_prompt"):
                latest_text = latest.get_langchain_prompt()
            if isinstance(latest_text, list):
                latest_text = json_dumps_prompt(latest_text)
            if latest_text == text:
                version = int(latest.version)
                if labels:
                    self._client.update_prompt(  # type: ignore[attr-defined]
                        name=name, version=version, new_labels=list(labels)
                    )
                return PromptRef(name=name, version=version, label=labels[0] if labels else None)
        except Exception as exc:
            log.debug("langfuse get_prompt(%s) before create: %r", name, exc)
        created = self._client.create_prompt(  # type: ignore[attr-defined]
            name=name, prompt=text, labels=list(labels) or None, type="text"
        )
        return PromptRef(
            name=name,
            version=int(created.version),
            label=labels[0] if labels else None,
        )

    async def get(self, name: str, *, label: str) -> PromptRef:
        prompt = self._client.get_prompt(name, label=label)  # type: ignore[attr-defined]
        return PromptRef(name=name, version=int(prompt.version), label=label)


def json_dumps_prompt(messages: list[object]) -> str:
    import json

    return json.dumps(messages, sort_keys=True)
