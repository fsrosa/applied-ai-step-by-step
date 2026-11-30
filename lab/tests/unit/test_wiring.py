from __future__ import annotations

from pathlib import Path

import pytest

from lab import wiring
from lab.adapters.langfuse_tracer import NoopTracer
from lab.adapters.settings import LAB_DIR, REPO_ROOT, Env, Paths, load_settings
from lab.adapters.spend_ledger import ReadOnlyLedger
from lab.lessons.demo import LESSON
from lab.orchestration.deps import ConfigError


def _settings(**env: object):  # type: ignore[no-untyped-def]
    values: dict[str, object] = {
        "langfuse_public_key": None,
        "langfuse_secret_key": None,
        "litellm_base_url": None,
        "litellm_master_key": None,
    } | env
    return load_settings(Paths(repo=REPO_ROOT, lab=LAB_DIR), Env(_env_file=None, **values))  # type: ignore[arg-type]


def test_no_langfuse_keys_means_a_noop_tracer() -> None:
    assert isinstance(wiring.tracer(_settings()), NoopTracer)


def test_fake_and_replay_never_write_the_ledger(tmp_path: Path) -> None:
    o = wiring.Overrides(cache_dir=tmp_path, ledger=tmp_path / "spend.jsonl")
    s = _settings()
    for deps in (wiring.fake_deps(s, o, LESSON), wiring.replay_deps(s, o, LESSON)):
        assert isinstance(deps.ledger, ReadOnlyLedger)


def test_live_needs_gateway_settings(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="LITELLM_BASE_URL"):
        wiring.live_deps(_settings(), wiring.Overrides(cache_dir=tmp_path), LESSON)
