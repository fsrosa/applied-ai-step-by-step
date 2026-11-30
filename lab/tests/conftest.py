from __future__ import annotations

import pytest

from lab.adapters.settings import Env


@pytest.fixture(autouse=True)
def _no_ambient_env(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keys exported in the developer's shell must not reach offline tests that build `Env`.
    `pg` and `live` tests read their endpoints from the environment on purpose."""
    if request.node.get_closest_marker("pg") or request.node.get_closest_marker("live"):
        return
    for name in Env.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
