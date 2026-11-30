"""Pure rules for lesson 8's gateway features: error classification and cache namespaces."""

from __future__ import annotations

from dataclasses import dataclass

from lab.domain.types import JSON, GatewayErrorKind

MESSAGE_LIMIT = 200


@dataclass(frozen=True)
class GatewayExpectations:
    """Gateway behaviour a lesson 8 variant demonstrates. Only calls made with `expect=True`
    (or `ctx.try_chat`) are covered, and only to the `[gateway_demo]` aliases of models.toml;
    every other call keeps the strict E11/E12 checks."""

    fallback_to: frozenset[str] = frozenset()  # aliases whose upstream may serve covered calls
    cache: bool = False  # covered calls may be gateway cache hits (lab-set namespace only)
    errors_as_data: bool = False  # `ctx.try_chat` returns failures as `GatewayError`
    note: str = ""  # disclosure appended to provenance.notes

    @property
    def is_default(self) -> bool:
        return self == GatewayExpectations()

    def config(self) -> dict[str, JSON]:
        """The `RunConfig.gateway` form (empty when default, so the hash is unchanged)."""
        if self.is_default:
            return {}
        fallback_to: list[JSON] = list(sorted(self.fallback_to))
        return {
            "fallback_to": fallback_to,
            "cache": self.cache,
            "errors_as_data": self.errors_as_data,
            "note": self.note,
        }


NO_EXPECTATIONS = GatewayExpectations()


def classify_gateway_error(
    status: int | None, body: str = "", *, timeout: bool = False
) -> GatewayErrorKind:
    """`status` None means no HTTP answer (refused connection, reset, timeout)."""
    if timeout:
        return "timeout"
    if status is None:
        return "connection"
    if status == 429:
        return "rate_limit"
    if status >= 500:
        return "server"
    lowered = body.lower()
    if status == 400 and ("guardrail" in lowered or "blocked:" in lowered):
        return "guardrail"
    return "client"


def cache_namespace(config_hash: str) -> str:
    """Per-run gateway cache namespace: every run starts cold, re-runs never share entries."""
    return f"lab-{config_hash}"


def requested_namespace(proxy: dict[str, JSON]) -> str | None:
    cache = proxy.get("cache")
    if isinstance(cache, dict):
        namespace = cache.get("namespace")
        return namespace if isinstance(namespace, str) else None
    return None
