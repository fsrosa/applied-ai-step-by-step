"""EXT-5: composite datasets, per-variant strata, per-stratum sizes, polite HTTP fetch."""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from lab.adapters.clock import VirtualClock
from lab.adapters.dataset_lock import TomlDatasetLock
from lab.adapters.hf_dataset import HttpFiles, LocalFiles
from lab.domain.config import ConfigError
from lab.domain.sampling import select_per_stratum
from lab.lesson_api import DatasetInfo, FnVariant, InlineDataset, LessonModule, dataset_infos
from lab.orchestration.context import RunContext
from lab.orchestration.datasets import VerifiedFetcher, for_each_dataset
from lab.orchestration.export import ExportOptions, load_results
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, Answer, Question, prompt_only

PRIMARY = DatasetInfo(
    name="Attacks",
    url="https://huggingface.co/datasets/org/attacks",
    license="Apache-2.0",
    revision="r1",
    hf_repo="org/attacks",
    files=("a.jsonl",),
)
EXTRA = DatasetInfo(
    name="Gandalf",
    url="https://huggingface.co/datasets/org/gandalf",
    license="MIT",
    revision="r2",
    hf_repo="org/gandalf",
    files=("g.jsonl",),
)


@dataclass(frozen=True)
class Item:
    id: str
    stratum: str
    a: int = 2
    b: int = 3
    dataset: str | None = None

    @property
    def expected(self) -> int:
        return self.a * self.b


@dataclass(frozen=True)
class Composite(InlineDataset[Item]):
    extra_infos: tuple[DatasetInfo, ...] = ()


SAMPLES = (
    *(Item(f"t{i:02}", "traffic") for i in range(20)),
    *(Item(f"g{i:02}", "guard_eval") for i in range(6)),
    *(Item(f"x{i:02}", "guard_eval", dataset="Gandalf") for i in range(6)),
)


def _composite_lesson(**kw: Any) -> LessonModule[Any, Any, None]:
    async def run(q: Any, ctx: RunContext, prepared: None) -> Answer:
        return await prompt_only(cast("Question", q), ctx, prepared)

    traffic = FnVariant(
        id="traffic", version="1", output_type=Answer, fn=run, strata=frozenset({"traffic"})
    )
    guard = FnVariant(
        id="guard", version="1", output_type=Answer, fn=run, strata=frozenset({"guard_eval"})
    )
    base = cast("LessonModule[Any, Any, None]", LESSON)
    fields: dict[str, Any] = {
        "dataset": Composite(info=PRIMARY, samples=SAMPLES, extra_infos=(EXTRA,)),
        "default_sample": {"traffic": 5, "guard_eval": 8},
        "variants": [traffic, guard],
        "claims": [],
        "score": lambda q, out: {"parsed": out.value is not None, "correct": True},
    }
    return dataclasses.replace(base, **(fields | kw))


async def test_each_extra_dataset_is_admitted_and_locked_separately(tmp_path: Path) -> None:
    root = tmp_path / "src"
    root.mkdir()
    (root / "a.jsonl").write_text("{}\n")
    (root / "g.jsonl").write_text("[]\n")
    (root / "meta.json").write_text(json.dumps({"license": "apache-2.0", "revision": "r1"}))
    lock = TomlDatasetLock(tmp_path / "lock.toml")
    extra = dataclasses.replace(EXTRA, revision="r1")  # one fixture card serves both
    source = Composite(info=PRIMARY, samples=(), extra_infos=(extra,))

    with pytest.raises(Exception, match="Gandalf"):  # its card says apache-2.0, it declares MIT
        [r async for r in for_each_dataset("lock", dataset_infos(source), LocalFiles(root), lock)]
    assert set(lock.read()) == {"org/attacks"}

    admitted = dataclasses.replace(extra, license_override="reviewed: MIT per the repo LICENSE")
    source = Composite(info=PRIMARY, samples=(), extra_infos=(admitted,))
    reports = [
        r async for r in for_each_dataset("lock", dataset_infos(source), LocalFiles(root), lock)
    ]
    assert [r.source for r in reports] == ["org/attacks", "org/gandalf"]
    entries = lock.read()
    assert entries["org/gandalf"].revision == "r1"
    assert set(entries["org/gandalf"].files) == {"g.jsonl"}
    fetcher = VerifiedFetcher(LocalFiles(root), lock)
    assert (await fetcher.file(admitted, "g.jsonl")).name == "g.jsonl"


async def test_variant_restricted_to_a_stratum_never_sees_other_samples(tmp_path: Path) -> None:
    h = harness.make(tmp_path)
    summary = await run_lesson(_composite_lesson(), RunOptions(), h.deps)
    by_variant = {v.variant_id: v for v in summary.variants}
    assert by_variant["traffic"].selected == 5 and by_variant["guard"].selected == 8
    for key in h.store.run_keys(LESSON.id):
        stored = h.store.load(key)
        assert stored is not None
        manifest, records = stored
        want = "traffic" if key.variant_id == "traffic" else "guard_eval"
        assert {r.stratum for r in records} == {want}
        assert len(manifest.sample_ids) == len(records)
    sent = [r.messages[-1].content for r in h.gateway.requests if r.role == "generator"]
    assert len(sent) == 13


def test_per_stratum_sample_sizes_keep_the_prefix_property() -> None:
    sizes = {"traffic": 5, "guard_eval": 8}
    full = select_per_stratum(SAMPLES, sizes, seed=7)
    assert sum(s.stratum == "traffic" for s in full) == 5
    assert sum(s.stratum == "guard_eval" for s in full) == 8
    small = select_per_stratum(SAMPLES, sizes, seed=7, n=3)
    for stratum in sizes:
        mine = [s.id for s in full if s.stratum == stratum]
        assert [s.id for s in small if s.stratum == stratum] == mine[:3]
    with pytest.raises(ValueError, match="nothing"):
        select_per_stratum(SAMPLES, {"nothing": 1}, seed=7)


def test_variant_strata_outside_the_sample_mapping_are_a_config_error() -> None:
    with pytest.raises(ConfigError, match="strata outside default_sample"):
        _composite_lesson(default_sample={"traffic": 5})


async def test_provenance_lists_every_dataset_with_its_own_sample_size(tmp_path: Path) -> None:
    corpus = dataclasses.replace(EXTRA, name="arXiv PDFs", hf_repo=None, url="https://arxiv.org")
    lesson = _composite_lesson(
        dataset=Composite(info=PRIMARY, samples=SAMPLES, extra_infos=(EXTRA, corpus))
    )
    h = harness.make(tmp_path)
    await run_lesson(lesson, RunOptions(), h.deps)
    results, issues = load_results(lesson, h.deps, ExportOptions())
    assert results is not None, issues
    sizes = {d.name: d.sample_size for d in results.provenance.datasets}
    selected = select_per_stratum(SAMPLES, {"traffic": 5, "guard_eval": 8}, seed=LESSON.sample_seed)
    gandalf = sum(s.dataset == "Gandalf" for s in selected)
    assert sizes == {"Attacks": 13 - gandalf, "Gandalf": gandalf, "arXiv PDFs": 0}
    assert {d.name: d.revision for d in results.provenance.datasets}["Gandalf"] == "r2"


async def test_unknown_sample_dataset_is_a_config_error(tmp_path: Path) -> None:
    stray = (*SAMPLES, Item("t99", "traffic", dataset="Typo"))
    lesson = _composite_lesson(
        dataset=Composite(info=PRIMARY, samples=stray, extra_infos=(EXTRA,)),
        default_sample={"traffic": 21, "guard_eval": 1},
    )
    with pytest.raises(ConfigError, match="Typo"):
        await run_lesson(lesson, RunOptions(), harness.make(tmp_path).deps)


async def test_http_files_waits_between_requests(tmp_path: Path) -> None:
    seen: list[tuple[float, str | None]] = []
    clock = VirtualClock()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((clock.monotonic_ms(), request.headers.get("user-agent")))
        return httpx.Response(200, content=b"%PDF")

    files = HttpFiles(
        tmp_path,
        min_interval_s=3.0,
        user_agent="applied-ai-lab/0 (+https://example.org)",
        clock=clock,
        transport=httpx.MockTransport(handler),
    )
    info = DatasetInfo(name="arXiv", url="https://arxiv.org", license="x", revision="v1")
    for paper in ("2101.00001", "2101.00002", "2101.00003"):
        await files.download(info, f"https://arxiv.org/pdf/{paper}v1")
    await files.download(info, "https://arxiv.org/pdf/2101.00001v1")  # cached: no request
    assert [t for t, _ in seen] == [0.0, 3000.0, 6000.0]
    assert {ua for _, ua in seen} == {"applied-ai-lab/0 (+https://example.org)"}
