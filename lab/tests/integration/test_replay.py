"""Cassettes: record the first N samples of a 'live' run, then replay them offline."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from lab.adapters.replay_gateway import CassetteStore, RecordingGateway, ReplayGateway
from lab.orchestration.runner import RunOptions, run_lesson
from tests import harness
from tests.toy_lesson import LESSON, fake_responder


async def _record(tmp_path: Path, samples: int) -> CassetteStore:
    live = harness.make(tmp_path / "live", mode="live", responder=fake_responder)
    cassettes = CassetteStore(tmp_path / "cassettes", LESSON.id)
    recorder = RecordingGateway(cassettes, live.gateway, samples_per_variant=3)
    deps = dataclasses.replace(live.deps, gateway=recorder)
    summary = await run_lesson(LESSON, RunOptions(sample=samples, max_usd=0.5), deps)
    assert summary.status == "complete"
    return cassettes


async def test_replay_reproduces_the_recorded_measurements(tmp_path: Path) -> None:
    cassettes = await _record(tmp_path, samples=3)
    live = harness.make(tmp_path / "live", mode="live", responder=fake_responder)

    replay = harness.make(tmp_path / "replay", mode="replay")
    gateway = ReplayGateway(cassettes, replay.clock)
    summary = await run_lesson(
        LESSON, RunOptions(sample=3), dataclasses.replace(replay.deps, gateway=gateway)
    )
    assert summary.status == "complete"
    assert gateway.served
    for key in replay.store.run_keys(LESSON.id):
        _, replayed = replay.store.load(key) or (None, [])
        recorded = live.store.load(key)
        assert recorded is not None
        assert [(r.sample_id, r.scores) for r in replayed] == [
            (r.sample_id, r.scores) for r in recorded[1]
        ]
        assert [c.usage for r in replayed for c in r.calls] == [
            c.usage for r in recorded[1] for c in r.calls
        ]


async def test_recording_keeps_only_the_cassette_window(tmp_path: Path) -> None:
    small = await _record(tmp_path / "a", samples=3)
    large = await _record(tmp_path / "b", samples=6)
    assert small.keys() == large.keys()


async def test_replay_outside_the_window_aborts_instead_of_calling_out(tmp_path: Path) -> None:
    cassettes = await _record(tmp_path, samples=3)
    replay = harness.make(tmp_path / "replay", mode="replay")
    gateway = ReplayGateway(cassettes, replay.clock)
    summary = await run_lesson(
        LESSON, RunOptions(sample=5), dataclasses.replace(replay.deps, gateway=gateway)
    )
    assert summary.status == "aborted" and summary.exit_code == 2
    assert summary.reason is not None and "no cassette" in summary.reason
