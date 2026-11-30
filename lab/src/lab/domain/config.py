"""Typed configuration (`lab/config/*.toml`). Loading lives in `adapters/settings.py`."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import Field, model_validator

from lab.domain.types import JSON, BudgetLimits, Record

type Provider = Literal["opencode", "openrouter"]


class ConfigError(RuntimeError):
    """The lesson or the lab configuration asks for something the lab cannot measure."""


class AliasConfig(Record):
    expected_upstream: str
    provider: Provider = "opencode"  # whose API key the gateway needs for this alias
    supports_seed: bool = False
    supports_json_schema_strict: bool = False
    rpm: int | None = None
    dimensions: int | None = None
    # "off": the gateway deployment turns reasoning off; `lab doctor --probe` asserts zero
    # reasoning tokens and `lab report` warns if a measured call shows any.
    reasoning: Literal["off", "unchecked"] = "unchecked"
    # Lab-side request extras (sent in `extra_body`), only for provider parameters the gateway
    # cannot set per deployment. Part of the run configuration.
    extra: dict[str, JSON] = Field(default_factory=dict)


class LessonModelsConfig(Record):
    roles: dict[str, str] = Field(default_factory=dict)


class GatewayDemoConfig(Record):
    """Aliases broken or opted into gateway features on purpose (lesson 8). Calls covered by
    a variant's gateway expectations may go only to these."""

    aliases: list[str] = Field(default_factory=list)


class ModelsConfig(Record):
    roles: dict[str, str]
    aliases: dict[str, AliasConfig]
    lessons: dict[str, LessonModelsConfig] = Field(default_factory=dict)
    gateway_demo: GatewayDemoConfig = Field(default_factory=GatewayDemoConfig)

    @model_validator(mode="after")
    def _demo_aliases_exist(self) -> Self:
        unknown = sorted(set(self.gateway_demo.aliases) - set(self.aliases))
        if unknown:
            raise ValueError(f"[gateway_demo] alias(es) not in [aliases]: {', '.join(unknown)}")
        return self

    def roles_for(self, lesson_id: str, roles: frozenset[str]) -> dict[str, str]:
        """role -> alias for the roles a lesson uses, with per-lesson overrides applied."""
        merged = self.roles | self.lessons.get(lesson_id, LessonModelsConfig()).roles
        missing = sorted(r for r in roles if r not in merged)
        if missing:
            raise KeyError(f"no alias configured for role(s): {', '.join(missing)}")
        return {r: merged[r] for r in sorted(roles)}

    def expected_upstreams(self, aliases: set[str] | list[str]) -> dict[str, str]:
        unknown = sorted(a for a in aliases if a not in self.aliases)
        if unknown:
            raise KeyError(f"alias(es) not in models.toml: {', '.join(unknown)}")
        return {a: self.aliases[a].expected_upstream for a in sorted(aliases)}

    def alias_extras(self, aliases: set[str] | list[str]) -> dict[str, dict[str, JSON]]:
        return {
            a: dict(self.aliases[a].extra)
            for a in sorted(aliases)
            if a in self.aliases and self.aliases[a].extra
        }

    def reasoning_off(self) -> frozenset[str]:
        return frozenset(a for a, c in self.aliases.items() if c.reasoning == "off")


class TracingConfig(Record):
    generations: Literal["gateway", "lab"] = "gateway"


class LabConfig(Record):
    concurrency: int = 4
    timeout_s: float = 60.0
    max_attempts: int = 4
    warmup_calls: int = 2
    probe_samples: int = 5
    safety_factor: float = 1.5
    max_usd: float = 0.50
    total_max_usd: float = 5.00
    max_tokens: int = 5_000_000
    transport_error_abort: float = 0.05
    min_samples_for_abort: int = 20
    default_completion_tokens: int = 256
    max_completion_tokens: int | None = 1024  # per call; bounds the estimate
    cassette_samples_per_variant: int = 5
    rerank_provider: Literal["gateway", "tei", "none"] = "gateway"
    tracing: TracingConfig = Field(default_factory=TracingConfig)

    def limits(self, max_usd: float | None = None) -> BudgetLimits:
        return BudgetLimits(
            max_usd=self.max_usd if max_usd is None else max_usd,
            total_max_usd=self.total_max_usd,
            max_tokens=self.max_tokens,
        )
