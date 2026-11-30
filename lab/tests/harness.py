"""Wiring for integration tests: fake gateway, virtual clock, tmp cache and tmp lessons dir."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lesson_contract import Catalog, canonical_json

from lab.adapters.clock import VirtualClock
from lab.adapters.contract_io import FsContractIO
from lab.adapters.fake_gateway import FakeGateway, FakeReranker, HashEmbedder, Responder
from lab.adapters.git import StaticGit
from lab.adapters.result_store import FsResultStore
from lab.adapters.spend_ledger import MemoryLedger
from lab.adapters.tokens import CharCounter
from lab.domain.config import AliasConfig, LabConfig, ModelsConfig
from lab.domain.types import Mode, PricingTable
from lab.orchestration.deps import Deps
from tests.builders import PRICING

MODELS = ModelsConfig(
    roles={
        "generator": "chat-small",
        "generator_alt": "chat-small-backup",
        "judge": "judge",
        "embedder": "embed",
        "reranker": "rerank",
    },
    aliases={
        "chat-small": AliasConfig(expected_upstream="deepseek-v4.1-flash", supports_seed=True),
        "chat-small-backup": AliasConfig(expected_upstream="glm-5.3-flash"),
        "judge": AliasConfig(expected_upstream="gpt-6-luna"),
        "embed": AliasConfig(expected_upstream="bge-m3", dimensions=1024),
        "rerank": AliasConfig(expected_upstream="BAAI/bge-reranker-base"),
    },
)
UPSTREAMS = {a: c.expected_upstream for a, c in MODELS.aliases.items()}


class NoFetch:
    async def file(self, info: Any, filename: str) -> Path:
        raise AssertionError("inline datasets do not fetch")


def catalog(*lesson_ids: str) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "tracks": [
            {
                "id": "foundations",
                "title": "Foundations",
                "lessons": [
                    {
                        "id": i,
                        "title": "Toy lesson" if i == "toy-lesson" else i.title(),
                        "status": "coming_soon",
                    }
                    for i in lesson_ids
                ],
            }
        ],
    }


@dataclass
class Harness:
    deps: Deps
    io: FsContractIO
    gateway: FakeGateway
    clock: VirtualClock
    ledger: MemoryLedger
    store: FsResultStore
    git: StaticGit


def make(
    tmp_path: Path,
    *,
    mode: Mode = "fake",
    responder: Responder | None = None,
    ledger: MemoryLedger | None = None,
    lab: LabConfig | None = None,
    pricing: PricingTable = PRICING,
    lesson_ids: tuple[str, ...] = ("toy-lesson",),
    start: dt.datetime | None = None,
) -> Harness:
    clock = VirtualClock(start)
    gateway = FakeGateway(UPSTREAMS, responder=responder, clock=clock)
    store = FsResultStore(tmp_path / "cache")
    ledger = ledger or MemoryLedger()
    git = StaticGit(commit="a" * 40)
    lessons = tmp_path / "lessons"
    lessons.mkdir(parents=True, exist_ok=True)
    (lessons / "catalog.json").write_text(
        canonical_json(Catalog.model_validate(catalog(*lesson_ids)))
    )
    deps = Deps(
        gateway=gateway,
        store=store,
        ledger=ledger,
        fetcher=NoFetch(),
        clock=clock,
        git=git,
        counter=CharCounter(),
        models=MODELS,
        lab=lab or LabConfig(warmup_calls=1),
        pricing=pricing,
        mode=mode,
        embeddings=HashEmbedder(UPSTREAMS),
        reranker=FakeReranker(UPSTREAMS),
    )
    return Harness(deps, FsContractIO(lessons), gateway, clock, ledger, store, git)
