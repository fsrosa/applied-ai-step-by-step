from __future__ import annotations

import pytest

from lab.adapters.settings import Env


@pytest.fixture(autouse=True)
def _no_ambient_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keys exported in the developer's shell must not reach tests that build `Env`."""
    for name in Env.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
