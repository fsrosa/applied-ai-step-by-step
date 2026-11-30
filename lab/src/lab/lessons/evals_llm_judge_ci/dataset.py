"""SummEval (MTEB copy): CNN/DailyMail articles with machine summaries rated by three experts.

Human label rule (fixed before any run): expert mean consistency 5.0 is faithful, <= 3.0 is
unfaithful, anything in between is excluded. Each eligible article contributes one summary of
each label, picked with a seeded choice keyed by article id.
"""

from __future__ import annotations

import random
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from pydantic import BaseModel

from lab.lesson_api import DatasetInfo
from lab.ports import DatasetFetcher

type Label = Literal["faithful", "unfaithful"]

REVISION = "bfc121155064afa2d81b5505682ffc0d96f4334c"
FILE = "data/test-00000-of-00001-35901af5f6649399.parquet"
SUBSET = "83 articles with both a clearly consistent and a clearly inconsistent machine summary"
PAIR_SEED = 20261130
_EPS = 1e-9

INFO = DatasetInfo(
    name="SummEval (Fabbri et al., 2021), MTEB copy",
    url="https://huggingface.co/datasets/mteb/summeval",
    license="MIT",
    revision=REVISION,
    subset=SUBSET,
    redistributable=True,
    hf_repo="mteb/summeval",
    files=(FILE,),
)


class LabeledSummary(BaseModel, frozen=True):
    summary_id: str  # "<article id>#<machine summary index>"
    text: str
    consistency: float  # expert mean, 1-5
    label: Label


class ArticleSample(BaseModel, frozen=True):
    id: str
    stratum: str = ""
    article: str
    faithful: LabeledSummary
    unfaithful: LabeledSummary

    @property
    def items(self) -> tuple[LabeledSummary, LabeledSummary]:
        return (self.faithful, self.unfaithful)


def label_of(consistency_mean: float) -> Label | None:
    if consistency_mean >= 5.0 - _EPS:
        return "faithful"
    if consistency_mean <= 3.0 + _EPS:
        return "unfaithful"
    return None


def _candidates(row: Mapping[str, Any], label: Label) -> list[LabeledSummary]:
    return [
        LabeledSummary(summary_id=f"{row['id']}#{i}", text=text, consistency=c, label=label)
        for i, (text, c) in enumerate(
            zip(row["machine_summaries"], row["consistency"], strict=True)
        )
        if label_of(c) == label
    ]


def pick_pair(row: Mapping[str, Any], seed: int = PAIR_SEED) -> ArticleSample | None:
    """One faithful and one unfaithful summary, or None when the article lacks either."""
    faithful, unfaithful = _candidates(row, "faithful"), _candidates(row, "unfaithful")
    if not faithful or not unfaithful:
        return None
    rng = random.Random(f"{seed}:{row['id']}")
    return ArticleSample(
        id=str(row["id"]),
        article=str(row["text"]),
        faithful=rng.choice(faithful),
        unfaithful=rng.choice(unfaithful),
    )


def parse_rows(rows: Sequence[Mapping[str, Any]], seed: int = PAIR_SEED) -> list[ArticleSample]:
    """Eligible articles in file order."""
    return [s for s in (pick_pair(r, seed) for r in rows) if s is not None]


class SummEvalSource:
    info = INFO

    async def load(self, fetcher: DatasetFetcher) -> Sequence[ArticleSample]:
        import pyarrow.parquet as pq  # type: ignore[import-untyped]

        path = await fetcher.file(INFO, FILE)
        return parse_rows(pq.read_table(path).to_pylist())


SOURCE = SummEvalSource()
