"""MultiWOZ 2.1 test goals (HttpFiles at a pinned commit) as TravelGoal samples."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Sequence
from io import BytesIO
from pathlib import Path
from typing import Any

from lab.lesson_api import DatasetInfo
from lab.lessons.multi_agent_supervisor_mcp.db import TravelDB, tables_from_zip_members
from lab.lessons.multi_agent_supervisor_mcp.goals import (
    ONE_DOMAIN,
    TWO_DOMAIN,
    TravelGoal,
    eligible_test_goals,
)
from lab.ports import DatasetFetcher

COMMIT = "fe0c8e65cfcd8462bd33c86e35f21addc84ca82b"
RAW = f"https://github.com/budzianowski/multiwoz/raw/{COMMIT}"
ZIP_URL = f"{RAW}/data/MultiWOZ_2.1.zip"
TRAIN_DB_URL = f"{RAW}/db/train_db.json"
ZIP_NAME = "MultiWOZ_2.1.zip"
TRAIN_NAME = "train_db.json"

# Verified at the pin (2026-11-30): eligible test goals by stratum.
EXPECTED_COUNTS = {ONE_DOMAIN: 110, TWO_DOMAIN: 369}

INFO = DatasetInfo(
    name="MultiWOZ 2.1 (test goals)",
    url="https://github.com/budzianowski/multiwoz",
    license="MIT",
    revision=COMMIT,
    subset="test goals over restaurant/hotel/attraction/train, no failure branches",
    redistributable=True,
    files=(ZIP_URL, TRAIN_DB_URL),
    license_override="SPDX MIT confirmed via GitHub license API (spdx_id: MIT) on 2026-11-30",
)


def _read_zip(data: bytes) -> tuple[dict[str, Any], list[str], dict[str, list[Any]]]:
    with zipfile.ZipFile(BytesIO(data)) as zf:
        # Refuse a Git LFS pointer masquerading as the archive.
        names = zf.namelist()
        if not any(n.endswith("data.json") for n in names):
            raise ValueError("MultiWOZ zip has no data.json; is it a Git LFS pointer?")
        dialogues = json.loads(zf.read("MultiWOZ_2.1/data.json"))
        test_ids = [
            line.strip()
            for line in zf.read("MultiWOZ_2.1/testListFile.txt").decode().splitlines()
            if line.strip()
        ]
        tables = tables_from_zip_members(lambda name: zf.read(name))
    return dialogues, test_ids, tables


def load_goals_and_db(
    zip_bytes: bytes, train_rows: list[dict[str, Any]]
) -> tuple[list[TravelGoal], TravelDB]:
    dialogues, test_ids, tables = _read_zip(zip_bytes)
    tables["train"] = train_rows
    goals = eligible_test_goals(dialogues, test_ids)
    return goals, TravelDB.from_tables(tables)


class MultiWozSource:
    """Pinned MultiWOZ zip + train timetable."""

    info = INFO

    def __init__(self, *, tables_out: Path | None = None) -> None:
        self._tables_out = tables_out

    async def load(self, fetcher: DatasetFetcher) -> Sequence[TravelGoal]:
        zip_path = await fetcher.file(INFO, ZIP_URL)
        train_path = await fetcher.file(INFO, TRAIN_DB_URL)
        # HttpFiles stores by URL digest with the URL's basename; accept either.
        zip_bytes = zip_path.read_bytes()
        if zip_bytes[:2] != b"PK":
            raise ValueError(
                f"{ZIP_URL} did not serve a zip archive (got {zip_bytes[:40]!r}); "
                "check for a Git LFS pointer"
            )
        train_rows = json.loads(train_path.read_text())
        goals, db = load_goals_and_db(zip_bytes, train_rows)
        counts = {
            ONE_DOMAIN: sum(1 for g in goals if g.stratum == ONE_DOMAIN),
            TWO_DOMAIN: sum(1 for g in goals if g.stratum == TWO_DOMAIN),
        }
        if counts != EXPECTED_COUNTS:
            raise ValueError(
                f"eligible counts at {COMMIT} are {counts}, expected {EXPECTED_COUNTS}"
            )
        if self._tables_out is not None:
            self._tables_out.mkdir(parents=True, exist_ok=True)
            payload = {
                "restaurant": list(db.restaurant),
                "hotel": list(db.hotel),
                "attraction": list(db.attraction),
                "train": list(db.train),
            }
            (self._tables_out / "multiwoz_tables.json").write_text(json.dumps(payload))
        return goals


class FixtureSource:
    """The committed 4-goal subset for offline tests."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self.info = DatasetInfo(
            name=INFO.name,
            url=INFO.url,
            license="MIT",
            revision=COMMIT,
            subset="fixture: 4 goals + DB rows",
            redistributable=True,
            files=("goals.json", "db.json"),
        )

    async def load(self, fetcher: DatasetFetcher) -> Sequence[TravelGoal]:
        del fetcher
        raw = json.loads((self._root / "goals.json").read_text())
        return eligible_test_goals(raw["dialogues"], raw["test_ids"])
