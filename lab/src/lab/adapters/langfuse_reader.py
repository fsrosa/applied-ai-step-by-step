"""Read Langfuse observations back after ingestion (EXT-16)."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from lab.domain.types import JSON
from lab.ports import Clock

log = logging.getLogger(__name__)


class FakeTraceReader:
    """Returns recorded observation lists keyed by trace id; `source` is read live (a
    `FakeGateway.traces` log), so generations logged during the run are visible to enrichment."""

    def __init__(
        self,
        fixtures: Mapping[str, Sequence[JSON]] | None = None,
        *,
        source: Mapping[str, Sequence[JSON]] | None = None,
    ) -> None:
        self._fixtures = {k: list(v) for k, v in (fixtures or {}).items()}
        self._source = source
        self.calls: list[str] = []

    async def observations(self, trace_id: str) -> list[JSON]:
        self.calls.append(trace_id)
        if trace_id in self._fixtures:
            return list(self._fixtures[trace_id])
        return list((self._source or {}).get(trace_id, []))


class LangfuseTraceReader:
    """`GET /api/public/v2/observations?traceId=` (Langfuse v4 events-only)."""

    def __init__(
        self,
        *,
        public_key: str,
        secret_key: str,
        base_url: str,
        clock: Clock,
        http: httpx.AsyncClient | None = None,
        poll_interval_s: float = 1.0,
        timeout_s: float = 120.0,
    ) -> None:
        self._auth = (public_key, secret_key)
        self._base = base_url.rstrip("/")
        self._clock = clock
        self._http = http
        self._poll_interval_s = poll_interval_s
        self._timeout_s = timeout_s

    async def observations(self, trace_id: str) -> list[JSON]:
        return await self.poll(trace_id, timeout_s=self._timeout_s)

    async def _fetch(self, client: httpx.AsyncClient, trace_id: str) -> list[JSON]:
        resp = await client.get(
            f"{self._base}/api/public/v2/observations",
            params={"traceId": trace_id},
            auth=self._auth,
        )
        resp.raise_for_status()
        body: Any = resp.json()
        data = body.get("data") if isinstance(body, dict) else body
        if not isinstance(data, list):
            return []
        return list(data)

    async def poll(self, trace_id: str, *, timeout_s: float | None = None) -> list[JSON]:
        """Poll until the observation count stops changing or `timeout_s` passes."""
        limit = self._timeout_s if timeout_s is None else timeout_s
        owns = self._http is None
        client = self._http or httpx.AsyncClient(timeout=30.0)
        started = self._clock.monotonic_ms()
        last: list[JSON] = []
        stable = 0
        try:
            while True:
                current = await self._fetch(client, trace_id)
                if len(current) == len(last) and current:
                    stable += 1
                    if stable >= 2:
                        return current
                else:
                    stable = 0
                last = current
                elapsed_s = (self._clock.monotonic_ms() - started) / 1000
                if elapsed_s >= limit:
                    return last
                await self._clock.sleep(self._poll_interval_s)
        finally:
            if owns:
                await client.aclose()
