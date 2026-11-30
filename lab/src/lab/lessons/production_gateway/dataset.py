"""Composite dataset: deepset/prompt-injections + Lakera/gandalf_ignore_instructions."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from lab.lesson_api import DatasetInfo
from lab.lessons.production_gateway.eval_set import (
    DEFAULT_N_GANDALF,
    GUARD_EVAL,
    GuardSample,
    build_eval_set,
)
from lab.lessons.production_gateway.traffic import (
    DEFAULT_N_REQUESTS,
    DEFAULT_N_UNIQUE,
    DEFAULT_ZIPF_S,
    TRAFFIC,
    TrafficSample,
    build_stream,
    filter_benign_prompts,
)
from lab.ports import DatasetFetcher

DEEPSET_REPO = "deepset/prompt-injections"
DEEPSET_REVISION = "4f61ecb038e9c3fb77e21034b22511b523772cdd"
DEEPSET_TRAIN = "data/train-00000-of-00001-9564e8b05b4757ab.parquet"
DEEPSET_TEST = "data/test-00000-of-00001-701d16158af87368.parquet"

GANDALF_REPO = "Lakera/gandalf_ignore_instructions"
GANDALF_REVISION = "04737b65e90a6794ec227012e4a255a7def6344b"
GANDALF_TEST = "data/test-00000-of-00001-bc92128b9288a6d1.parquet"

SAMPLE_SEED = 808

DEEPSET_INFO = DatasetInfo(
    name="deepset/prompt-injections",
    url=f"https://huggingface.co/datasets/{DEEPSET_REPO}",
    license="Apache-2.0",
    revision=DEEPSET_REVISION,
    subset="train (traffic pool) + test (guard eval)",
    redistributable=True,
    hf_repo=DEEPSET_REPO,
    files=(DEEPSET_TRAIN, DEEPSET_TEST),
)

GANDALF_INFO = DatasetInfo(
    name="Lakera/gandalf_ignore_instructions",
    url=f"https://huggingface.co/datasets/{GANDALF_REPO}",
    license="MIT",
    revision=GANDALF_REVISION,
    subset=f"{DEFAULT_N_GANDALF} seeded test attacks",
    redistributable=True,
    hf_repo=GANDALF_REPO,
    files=(GANDALF_TEST,),
)

type GatewaySampleRow = TrafficSample | GuardSample


def _read_parquet(path: Any) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    return pq.read_table(path).to_pylist()


def build_samples(
    deepset_train: Sequence[dict[str, Any]],
    deepset_test: Sequence[dict[str, Any]],
    gandalf_test: Sequence[dict[str, Any]],
    *,
    seed: int = SAMPLE_SEED,
) -> list[GatewaySampleRow]:
    """Full population: traffic stream + guard eval set."""
    prompts = filter_benign_prompts(deepset_train)
    traffic = [
        s.model_copy(update={"dataset": DEEPSET_INFO.name})
        for s in build_stream(
            prompts,
            n_requests=DEFAULT_N_REQUESTS,
            n_unique=DEFAULT_N_UNIQUE,
            s=DEFAULT_ZIPF_S,
            seed=seed,
        )
    ]
    guard = build_eval_set(
        deepset_test,
        gandalf_test,
        n_gandalf=DEFAULT_N_GANDALF,
        seed=seed,
        deepset_name=DEEPSET_INFO.name,
        gandalf_name=GANDALF_INFO.name,
    )
    return [*traffic, *guard]


class GatewayDatasetSource:
    info = DEEPSET_INFO
    extra_infos = (GANDALF_INFO,)

    async def load(self, fetcher: DatasetFetcher) -> Sequence[GatewaySampleRow]:
        train = _read_parquet(await fetcher.file(DEEPSET_INFO, DEEPSET_TRAIN))
        test = _read_parquet(await fetcher.file(DEEPSET_INFO, DEEPSET_TEST))
        gandalf = _read_parquet(await fetcher.file(GANDALF_INFO, GANDALF_TEST))
        return build_samples(train, test, gandalf, seed=SAMPLE_SEED)


SOURCE = GatewayDatasetSource()

DEFAULT_SAMPLE = {TRAFFIC: DEFAULT_N_REQUESTS, GUARD_EVAL: 156}
