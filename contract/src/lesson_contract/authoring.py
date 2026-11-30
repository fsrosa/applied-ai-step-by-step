"""Thin constructors so the lab can author scenes concisely.

Every helper returns a validated contract model and adds no rules or defaults of its own.

    app = entity("app", "service", "App", 2, 1, sublabel="FastAPI", status="active")
    llm = entity("llm", "llm", "LLM", 4, 1, sublabel="via LiteLLM")
    s = scene(
        entities=[app, llm],
        links=[link("app", "llm", arrow="both")],
        flows=sequence(
            flow("prompt", "app", "llm"),
            flow("answer", "llm", "app", kind="response"),
        ),
    )
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from lesson_contract.formatting import format_value as format_value
from lesson_contract.models import (
    Badge,
    BadgeTone,
    Callout,
    CalloutKind,
    Change,
    Chapter,
    CodeLanguage,
    CodeSnippet,
    Entity,
    EntityKind,
    EntityStatus,
    Flow,
    FlowKind,
    Group,
    Link,
    LinkArrow,
    LinkStyle,
    Measurement,
    Scene,
    Step,
)


def badge(text: str, tone: BadgeTone = "neutral") -> Badge:
    return Badge(text=text, tone=tone)


def entity(
    id: str,
    kind: EntityKind,
    label: str,
    col: int,
    row: int,
    *,
    sublabel: str | None = None,
    status: EntityStatus = "idle",
    badges: Iterable[Badge] = (),
) -> Entity:
    return Entity(
        id=id,
        kind=kind,
        label=label,
        sublabel=sublabel,
        col=col,
        row=row,
        status=status,
        badges=list(badges),
    )


def link(
    source: str,
    target: str,
    *,
    id: str | None = None,
    label: str | None = None,
    style: LinkStyle = "solid",
    arrow: LinkArrow = "end",
) -> Link:
    """Link id defaults to `<source>-<target>`."""
    return Link(
        id=id or f"{source}-{target}",
        source=source,
        target=target,
        label=label,
        style=style,
        arrow=arrow,
    )


def flow(
    id: str,
    *path: str,
    kind: FlowKind = "request",
    label: str | None = None,
    payload: str | None = None,
    order: int = 0,
    duration_ms: float | None = None,
) -> Flow:
    return Flow(
        id=id,
        path=list(path),
        kind=kind,
        label=label,
        payload=payload,
        order=order,
        duration_ms=duration_ms,
    )


def sequence(*groups: Flow | Iterable[Flow], start: int = 0) -> list[Flow]:
    """Assigns ascending `order`: one argument per beat; a list/tuple of flows plays together."""
    out: list[Flow] = []
    for offset, beat in enumerate(groups):
        flows = [beat] if isinstance(beat, Flow) else list(beat)
        out += [evolve(f, order=start + offset) for f in flows]
    return out


def group(id: str, label: str, *members: str) -> Group:
    return Group(id=id, label=label, members=list(members))


def scene(
    *,
    entities: Iterable[Entity],
    links: Iterable[Link] = (),
    flows: Iterable[Flow] = (),
    groups: Iterable[Group] = (),
) -> Scene:
    return Scene(entities=list(entities), links=list(links), flows=list(flows), groups=list(groups))


def added(text: str) -> Change:
    return Change(op="add", text=text)


def updated(text: str) -> Change:
    return Change(op="update", text=text)


def removed(text: str) -> Change:
    return Change(op="remove", text=text)


def callout(kind: CalloutKind, text: str) -> Callout:
    return Callout(kind=kind, text=text)


def code(language: CodeLanguage, source: str, caption: str | None = None) -> CodeSnippet:
    return CodeSnippet(language=language, source=source, caption=caption)


def measured(variant: str, sample_size: int) -> Measurement:
    return Measurement(variant=variant, sample_size=sample_size)


def step(
    id: str,
    *,
    short: str,
    chapter: Chapter,
    title: str,
    body: str | Sequence[str],
    scene: Scene,
    metrics: Mapping[str, float | None],
    callout: Callout | None = None,
    changes: Iterable[Change] = (),
    code: CodeSnippet | None = None,
    in_production: str | Sequence[str] = (),
    measurement: Measurement | None = None,
    trace_url: str | None = None,
) -> Step:
    """`body` and `in_production` accept a single paragraph or a list of paragraphs."""
    return Step(
        id=id,
        short=short,
        chapter=chapter,
        title=title,
        body=_paragraphs(body),
        callout=callout,
        changes=list(changes),
        code=code,
        in_production=_paragraphs(in_production),
        metrics=dict(metrics),
        measurement=measurement,
        trace_url=trace_url,
        scene=scene,
    )


def evolve[M: BaseModel](model: M, **changes: Any) -> M:
    """Copy of `model` with `changes` applied, re-validated (unlike `model_copy(update=...)`)."""
    return type(model).model_validate({**model.model_dump(), **changes})


def _paragraphs(text: str | Sequence[str]) -> list[str]:
    return [text] if isinstance(text, str) else list(text)
