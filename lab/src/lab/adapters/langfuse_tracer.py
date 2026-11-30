"""Tracing: Langfuse (SDK v5, OTel-based) and a no-op tracer (spec §6.6).

One trace per (variant run, sample) with a deterministic trace id; the lab emits spans, and the
gateway's Langfuse callback nests its generations under the lab's `traceparent`. Tracing
failures never fail a run: they are counted in `errors` and swallowed.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext
from typing import Any

from lab.domain.types import JSON, Usage

log = logging.getLogger(__name__)


class NoopSpan:
    trace_id: str | None = None

    def span(
        self, name: str, metadata: Mapping[str, JSON] | None = None
    ) -> AbstractContextManager[NoopSpan]:
        return nullcontext(self)

    def traceparent(self) -> str | None:
        return None

    def update(self, *, output: JSON = None, metadata: Mapping[str, JSON] | None = None) -> None:
        return None

    def score(self, name: str, value: float | bool) -> None:
        return None

    def generation(self, **kwargs: Any) -> None:
        return None


class NoopTracer:
    def sample_span(self, **kwargs: Any) -> AbstractContextManager[NoopSpan]:
        return nullcontext(NoopSpan())

    def flush(self) -> None:
        return None


class LangfuseSpanHandle:
    def __init__(self, tracer: LangfuseTracer, observation: Any) -> None:
        self._tracer = tracer
        self._obs = observation

    @property
    def trace_id(self) -> str | None:
        return str(self._obs.trace_id)

    def traceparent(self) -> str | None:
        return f"00-{self._obs.trace_id}-{self._obs.id}-01"

    @contextmanager
    def _child(
        self, name: str, metadata: Mapping[str, JSON] | None
    ) -> Iterator[LangfuseSpanHandle]:
        try:
            cm = self._obs.start_as_current_observation(name=name, metadata=dict(metadata or {}))
            child = cm.__enter__()
        except Exception as exc:
            self._tracer.failed(exc)
            yield self
            return
        try:
            yield LangfuseSpanHandle(self._tracer, child)
        finally:
            try:
                cm.__exit__(None, None, None)
            except Exception as exc:
                self._tracer.failed(exc)

    def span(
        self, name: str, metadata: Mapping[str, JSON] | None = None
    ) -> AbstractContextManager[LangfuseSpanHandle]:
        return self._child(name, metadata)

    def update(self, *, output: JSON = None, metadata: Mapping[str, JSON] | None = None) -> None:
        self._tracer.guard(lambda: self._obs.update(output=output, metadata=dict(metadata or {})))

    def score(self, name: str, value: float | bool) -> None:
        self._tracer.guard(lambda: self._obs.score_trace(name=name, value=float(value)))

    def generation(
        self,
        *,
        name: str,
        model: str,
        usage: Usage,
        cost_usd: float | None,
        latency_ms: float,
        ttft_ms: float | None,
        input: JSON,
        output: JSON,
    ) -> None:
        def emit() -> None:
            start = dt.datetime.now(dt.UTC) - dt.timedelta(milliseconds=latency_ms)
            first = start + dt.timedelta(milliseconds=ttft_ms) if ttft_ms is not None else None
            gen = self._obs.start_observation(
                name=name,
                as_type="generation",
                model=model,
                input=input,
                output=output,
                completion_start_time=first,
                usage_details={
                    "input": usage.prompt_tokens,
                    "output": usage.completion_tokens,
                    "cached_input": usage.cached_prompt_tokens,
                },
                cost_details={"total": cost_usd} if cost_usd is not None else None,
            )
            gen.end()

        self._tracer.guard(emit)


class LangfuseTracer:
    """Requires `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL`."""

    def __init__(self, *, public_key: str, secret_key: str, base_url: str) -> None:
        from langfuse import Langfuse

        self._client = Langfuse(public_key=public_key, secret_key=secret_key, base_url=base_url)
        self.errors = 0

    def failed(self, exc: Exception) -> None:
        self.errors += 1
        log.warning("langfuse tracing failed: %r", exc)

    def guard(self, fn: Any) -> None:
        try:
            fn()
        except Exception as exc:
            self.failed(exc)

    @contextmanager
    def sample_span(
        self,
        *,
        lesson: str,
        variant: str,
        run_id: str,
        sample_id: str,
        mode: str,
        trace_seed: str,
        metadata: Mapping[str, JSON],
    ) -> Iterator[LangfuseSpanHandle | NoopSpan]:
        from langfuse import Langfuse, propagate_attributes

        try:
            trace_id = Langfuse.create_trace_id(seed=trace_seed)
            attrs = propagate_attributes(
                session_id=f"{lesson}:{variant}:{run_id}",
                tags=[f"lesson:{lesson}", f"variant:{variant}", f"run:{run_id}", f"mode:{mode}"],
                trace_name=f"{lesson}/{variant}",
                metadata={"sample_id": sample_id, **{k: str(v) for k, v in metadata.items()}},
            )
            attrs.__enter__()
            cm = self._client.start_as_current_observation(
                trace_context={"trace_id": trace_id},
                name=f"{lesson}/{variant}",
                metadata={"sample_id": sample_id},
            )
            obs = cm.__enter__()
        except Exception as exc:
            self.failed(exc)
            yield NoopSpan()
            return
        try:
            yield LangfuseSpanHandle(self, obs)
        finally:
            for exit_cm in (cm, attrs):
                try:
                    exit_cm.__exit__(None, None, None)
                except Exception as exc:
                    self.failed(exc)

    def auth_check(self) -> bool:
        return bool(self._client.auth_check())

    def flush(self) -> None:
        self.guard(self._client.flush)
