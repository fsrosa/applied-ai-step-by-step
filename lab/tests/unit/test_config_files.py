"""The committed lab/config files load, and agree with the gateway config when it exists."""

from __future__ import annotations

import pytest

from lab.adapters.settings import (
    LAB_DIR,
    REPO_ROOT,
    Env,
    Paths,
    Settings,
    load_lab,
    load_settings,
)
from lab.domain.models import upstream_id

DECISIONS = {
    "chat-small": "deepseek-v4.1-flash",
    "chat-small-backup": "google/gemini-3.1-flash-lite",
    "chat-alt": "google/gemini-3.1-flash-lite",
    "chat-large": "kimi-k3.1-pro",
    "chat-large-backup": "gpt-6-luna",
    "judge": "gpt-6-luna",
    "embed": "qwen3-embedding-8b",
    "rerank": "BAAI/bge-reranker-base",
}


def _settings() -> Settings:
    return load_settings(Paths(repo=REPO_ROOT, lab=LAB_DIR), Env(_env_file=None))


def test_alias_table_matches_the_decisions() -> None:
    models = _settings().models
    assert {a: models.aliases[a].expected_upstream for a in DECISIONS} == DECISIONS
    assert models.aliases["embed"].dimensions == 1024


def test_only_the_gemini_aliases_need_the_openrouter_key() -> None:
    aliases = _settings().models.aliases
    assert {a for a, c in aliases.items() if c.provider == "openrouter"} == {
        "chat-small-backup",
        "chat-alt",
    }


def test_every_upstream_has_a_price() -> None:
    s = _settings()
    upstreams = {a.expected_upstream for a in s.models.aliases.values()}
    assert upstreams <= set(s.pricing.models)


def test_lab_defaults_match_the_spec() -> None:
    lab = _settings().lab
    assert (lab.max_usd, lab.total_max_usd, lab.max_tokens) == (0.5, 5.0, 5_000_000)
    assert lab.safety_factor == 1.5


def test_env_can_lower_but_not_raise_the_total_cap() -> None:
    path = LAB_DIR / "config" / "lab.toml"
    assert load_lab(path, Env(_env_file=None, lab_total_max_usd=2.0)).total_max_usd == 2.0
    assert load_lab(path, Env(_env_file=None, lab_total_max_usd=50.0)).total_max_usd == 5.0
    with pytest.raises(ValueError, match="exceed"):
        Env(_env_file=None, lab_max_usd=6.0, lab_total_max_usd=5.0)


def test_prices_and_aliases_equal_the_gateway_config() -> None:
    yaml = pytest.importorskip("yaml")
    path = REPO_ROOT / "infra" / "litellm" / "config.yaml"
    if not path.exists():
        pytest.skip("infra/litellm/config.yaml not present")
    s = _settings()
    rows = yaml.safe_load(path.read_text())["model_list"]
    for row in rows:
        alias = row["model_name"]
        upstream = upstream_id(row["litellm_params"]["model"])
        assert s.models.aliases[alias].expected_upstream == upstream, alias
        info = row.get("model_info") or {}
        price = s.pricing.models[upstream]
        assert price.input_per_mtok == pytest.approx(info.get("input_cost_per_token", 0) * 1e6)
        assert price.output_per_mtok == pytest.approx(info.get("output_cost_per_token", 0) * 1e6), (
            alias
        )
        if "cache_read_input_token_cost" in info:
            assert price.cached_input_per_mtok == pytest.approx(
                info["cache_read_input_token_cost"] * 1e6
            ), alias
