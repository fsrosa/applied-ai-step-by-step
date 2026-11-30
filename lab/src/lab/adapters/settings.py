"""Environment (root `.env`) and `lab/config/*.toml` loading."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from lab.domain.config import LabConfig, ModelsConfig
from lab.domain.types import Price, PricingTable, SurchargeWindow

LAB_DIR = Path(__file__).resolve().parents[3]
REPO_ROOT = LAB_DIR.parent


class Env(BaseSettings):
    """Variable names are the infra plan's (`.env.example`). Model calls go through the gateway
    only. The lab sends `OPENCODE_API_KEY` to one place, OpenCode Go's read-only allowance
    endpoint (`/v1/usage`); `OPENROUTER_API_KEY` is never sent, only reported (`lab doctor`)."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    litellm_base_url: str | None = None
    litellm_master_key: str | None = None
    opencode_api_key: str | None = None
    openrouter_api_key: str | None = None
    langfuse_base_url: str | None = None
    langfuse_host: str | None = None
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_init_project_id: str | None = None
    langfuse_public_url: str | None = None
    pgvector_url: str | None = None
    tei_rerank_url: str | None = None
    hf_token: str | None = None
    lab_max_usd: float | None = None
    lab_total_max_usd: float | None = None
    lab_max_tokens: int | None = None
    docling_url: str | None = None
    lab_tracing_generations: str | None = None  # "gateway" | "lab"; overrides lab.toml

    @model_validator(mode="after")
    def _caps_are_consistent(self) -> Env:
        if (
            self.lab_max_usd is not None
            and self.lab_total_max_usd is not None
            and self.lab_max_usd > self.lab_total_max_usd
        ):
            raise ValueError(
                f"LAB_MAX_USD ({self.lab_max_usd}) cannot exceed LAB_TOTAL_MAX_USD"
                f" ({self.lab_total_max_usd})"
            )
        return self

    @property
    def langfuse_configured(self) -> bool:
        return bool(
            self.langfuse_public_key and self.langfuse_secret_key and self.langfuse_base_url
        )


def _toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        return tomllib.load(f)


def load_models(path: Path) -> ModelsConfig:
    return ModelsConfig.model_validate(_toml(path))


def load_pricing(path: Path) -> PricingTable:
    data = _toml(path)
    return PricingTable(
        version=str(data["version"]),
        source=str(data.get("source", "")),
        models={name: Price.model_validate(p) for name, p in data["models"].items()},
        surcharge_windows=[
            SurchargeWindow.model_validate(w) for w in data.get("surcharge_windows", [])
        ],
    )


def load_lab(path: Path, env: Env) -> LabConfig:
    """lab.toml, with env overrides. `LAB_TOTAL_MAX_USD` can only lower the reviewed total."""
    config = LabConfig.model_validate(_toml(path))
    updates: dict[str, Any] = {}
    if env.lab_max_usd is not None:
        updates["max_usd"] = env.lab_max_usd
    if env.lab_total_max_usd is not None:
        updates["total_max_usd"] = min(env.lab_total_max_usd, config.total_max_usd)
    if env.lab_max_tokens is not None:
        updates["max_tokens"] = env.lab_max_tokens
    if env.lab_tracing_generations in ("gateway", "lab"):
        updates["tracing"] = config.tracing.model_copy(
            update={"generations": env.lab_tracing_generations}
        )
    config = config.model_copy(update=updates)
    if config.max_usd > config.total_max_usd:
        raise ValueError(
            f"per-run cap {config.max_usd} exceeds the total cap {config.total_max_usd}"
        )
    return config


@dataclass(frozen=True)
class Paths:
    repo: Path
    lab: Path

    @property
    def config(self) -> Path:
        return self.lab / "config"

    @property
    def cache(self) -> Path:
        return self.lab / ".cache"

    @property
    def ledger(self) -> Path:
        return self.lab / "spend.jsonl"

    @property
    def lessons(self) -> Path:
        return self.repo / "lessons"

    @property
    def datasets_lock(self) -> Path:
        return self.lab / "datasets.lock.toml"

    @property
    def cassettes(self) -> Path:
        return self.lab / "tests" / "fixtures" / "cassettes"


@dataclass(frozen=True)
class Settings:
    env: Env
    models: ModelsConfig
    pricing: PricingTable
    lab: LabConfig
    paths: Paths


def load_settings(paths: Paths | None = None, env: Env | None = None) -> Settings:
    paths = paths or Paths(repo=REPO_ROOT, lab=LAB_DIR)
    env = env or Env()
    return Settings(
        env=env,
        models=load_models(paths.config / "models.toml"),
        pricing=load_pricing(paths.config / "pricing.toml"),
        lab=load_lab(paths.config / "lab.toml", env),
        paths=paths,
    )
