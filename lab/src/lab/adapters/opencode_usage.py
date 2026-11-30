"""OpenCode Go allowance: `GET https://opencode.ai/inference/go/v1/usage` (decisions, verified
2026-11-30). Called directly, not through the gateway, so it needs the lab's own User-Agent
(Cloudflare rejects generic HTTP-library agents)."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

import httpx

from lab.domain.opencode_go import GoUsage, parse_usage

USAGE_URL = "https://opencode.ai/inference/go/v1/usage"


def user_agent() -> str:
    try:
        return f"applied-ai-lab/{version('lab')}"
    except PackageNotFoundError:
        return "applied-ai-lab/dev"


class UsageUnavailableError(RuntimeError):
    pass


class OpenCodeUsage:
    def __init__(
        self,
        api_key: str,
        *,
        http: httpx.AsyncClient | None = None,
        url: str = USAGE_URL,
        timeout_s: float = 10.0,
    ) -> None:
        self._key = api_key
        self._http = http
        self._url = url
        self._timeout = timeout_s

    async def read(self) -> GoUsage:
        client = self._http or httpx.AsyncClient(timeout=self._timeout)
        try:
            resp = await client.get(
                self._url,
                headers={"Authorization": f"Bearer {self._key}", "User-Agent": user_agent()},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise UsageUnavailableError(f"{type(exc).__name__}: {exc}") from exc
        finally:
            if self._http is None:
                await client.aclose()
        if resp.status_code >= 400:
            raise UsageUnavailableError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            return parse_usage(resp.json())
        except ValueError as exc:
            raise UsageUnavailableError(str(exc)) from exc

    async def __call__(self) -> GoUsage | None:
        """The `QuotaProbe` port: None when the allowance cannot be read (never blocks a run)."""
        try:
            return await self.read()
        except UsageUnavailableError:
            return None
