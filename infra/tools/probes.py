"""Layer 3: HTTP, docker compose and socket adapters, plus the live implementation of each smoke check."""

from __future__ import annotations

import base64
import json
import os
import socket
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from tools import fixtures as fx
from tools.derivers import (
    Status,
    alt_reply_issues,
    cache_hit_observed,
    classify_http_failure,
    cosine,
    expected_aliases,
    fallback_observed,
    guardrail_issues,
    make_traceparent,
    rerank_count_issues,
    rerank_order_ok,
    services_health_issues,
    slow_fallback_issues,
    verdict_valid,
)
from tools.runner import Clock, poll

REPO = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class HttpResponse:
    status: int | None  # None: connection refused / timed out
    headers: dict[str, str]
    body: str
    elapsed_s: float

    def json(self) -> Any:
        return json.loads(self.body)


def http(
    method: str,
    url: str,
    headers: Mapping[str, str] | None = None,
    json_body: object | None = None,
    timeout: float = 30,
) -> HttpResponse:
    data = json.dumps(json_body).encode() if json_body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode()
            return HttpResponse(
                resp.status, {k.lower(): v for k, v in resp.headers.items()}, body, time.monotonic() - start
            )
    except urllib.error.HTTPError as err:
        body = err.read().decode(errors="replace")
        return HttpResponse(err.code, {k.lower(): v for k, v in err.headers.items()}, body, time.monotonic() - start)
    except (urllib.error.URLError, ConnectionError, TimeoutError) as err:
        return HttpResponse(None, {}, str(err), time.monotonic() - start)


def multipart(fields: Sequence[tuple[str, str]], files: Sequence[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    """Encode form fields and (name, filename, content) files; returns (body, content type)."""
    boundary = f"smoke-{os.urandom(8).hex()}"
    parts: list[bytes] = []
    for name, value in fields:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, filename, content in files:
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        )
        parts.append(head.encode() + content + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def http_bytes(method: str, url: str, body: bytes, content_type: str, timeout: float) -> HttpResponse:
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": content_type})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode()
            return HttpResponse(
                resp.status, {k.lower(): v for k, v in resp.headers.items()}, text, time.monotonic() - start
            )
    except urllib.error.HTTPError as err:
        text = err.read().decode(errors="replace")
        return HttpResponse(err.code, {k.lower(): v for k, v in err.headers.items()}, text, time.monotonic() - start)
    except (urllib.error.URLError, ConnectionError, TimeoutError) as err:
        return HttpResponse(None, {}, str(err), time.monotonic() - start)


def compose_argv(env_file: Path) -> list[str]:
    return [
        "docker",
        "compose",
        "--project-directory",
        str(REPO / "infra"),
        "--env-file",
        str(env_file),
        "-f",
        str(REPO / "infra" / "compose.yaml"),
    ]


def compose_ps(env_file: Path) -> list[dict[str, object]]:
    """All containers of the project, including exited one-shots."""
    out = subprocess.run(
        [*compose_argv(env_file), "ps", "-a", "--format", "json"], capture_output=True, text=True, check=True
    ).stdout.strip()
    if not out:
        return []
    if out.startswith("["):
        return list(json.loads(out))
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def compose_exec(env_file: Path, service: str, argv: Sequence[str]) -> tuple[int, str]:
    proc = subprocess.run(
        [*compose_argv(env_file), "exec", "-T", service, *argv], capture_output=True, text=True, timeout=60
    )
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def published_ports(states: Sequence[Mapping[str, object]]) -> set[int]:
    ports: set[int] = set()
    for s in states:
        publishers = s.get("Publishers")
        for pub in publishers if isinstance(publishers, list) else []:
            if isinstance(pub, Mapping) and pub.get("PublishedPort"):
                ports.add(int(pub["PublishedPort"]))
    return ports


def _attempts_note(attempts: int) -> str:
    return f" (attempt {attempts}: earlier 429/5xx retried)" if attempts > 1 else ""


def _fail(service: str, resp: HttpResponse) -> tuple[Status, str]:
    d = classify_http_failure(service, resp.status, resp.body)
    return "fail", f"{d.message} {d.fix}"


class LiveProbes:
    """One method per smoke check id (dots become underscores)."""

    def __init__(self, env: Mapping[str, str], env_file: Path, clock: Clock) -> None:
        self.env = env
        self.env_file = env_file
        self.clock = clock
        self.litellm = env["LITELLM_BASE_URL"].rstrip("/")
        self.langfuse = env["LANGFUSE_HOST"].rstrip("/")
        self.tei = env.get("TEI_RERANK_URL", "http://localhost:8080").rstrip("/")
        self.docling = env.get("DOCLING_URL", "http://127.0.0.1:5001").rstrip("/")
        self.gw_auth = {"Authorization": f"Bearer {env['LITELLM_MASTER_KEY']}"}
        token = base64.b64encode(f"{env['LANGFUSE_PUBLIC_KEY']}:{env['LANGFUSE_SECRET_KEY']}".encode()).decode()
        self.lf_auth = {"Authorization": f"Basic {token}"}
        self.chat_trace_id: str | None = None
        self.rerank_trace_id: str | None = None
        # OpenCode Go asks for a stable session id per conversation; one per smoke run.
        self.llm_headers = {**self.gw_auth, "x-opencode-session": f"{fx.SMOKE_TAG}-{os.urandom(6).hex()}"}

    def run_check(self, check_id: str) -> tuple[Status, str]:
        method: Callable[[], tuple[Status, str]] = getattr(self, check_id.replace(".", "_"))
        return method()

    # --- containers ---------------------------------------------------------

    def docker_services_healthy(self) -> tuple[Status, str]:
        states = compose_ps(self.env_file)
        issues = services_health_issues(states)
        if issues:
            return "fail", "; ".join(issues) + ". See `make infra-logs SERVICE=<name>`."
        return "pass", f"{len(states)} containers ok"

    # --- Langfuse -----------------------------------------------------------

    def langfuse_health(self) -> tuple[Status, str]:
        r = http("GET", f"{self.langfuse}/api/public/health", timeout=10)
        return ("pass", r.body[:80]) if r.status == 200 else _fail("langfuse-web", r)

    def langfuse_worker_health(self) -> tuple[Status, str]:
        r = http("GET", "http://localhost:3030/api/health", timeout=10)
        return ("pass", "ok") if r.status == 200 else _fail("langfuse-worker", r)

    def langfuse_auth(self) -> tuple[Status, str]:
        r = http("GET", f"{self.langfuse}/api/public/projects", self.lf_auth, timeout=10)
        if r.status != 200:
            return _fail("langfuse", r)
        ids = [p["id"] for p in r.json().get("data", [])]
        want = self.env["LANGFUSE_INIT_PROJECT_ID"]
        if ids != [want]:
            return "fail", f"keys belong to projects {ids}, expected [{want!r}]"
        return "pass", f"project {want!r}"

    def _observations(self, trace_id: str) -> list[dict[str, Any]] | None:
        r = http(
            "GET",
            f"{self.langfuse}/api/public/v2/observations?traceId={trace_id}&fields=core,basic,model,usage,trace_context",
            self.lf_auth,
            timeout=10,
        )
        data = r.json().get("data", []) if r.status == 200 else []
        return data or None

    def langfuse_ingest_roundtrip(self) -> tuple[Status, str]:
        _, trace_id = make_traceparent(os.urandom(16), os.urandom(8))
        span_id = os.urandom(8).hex()
        now = time.time_ns()
        payload = {
            "resourceSpans": [
                {
                    "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": fx.SMOKE_TAG}}]},
                    "scopeSpans": [
                        {
                            "scope": {"name": fx.SMOKE_TAG},
                            "spans": [
                                {
                                    "traceId": trace_id,
                                    "spanId": span_id,
                                    "name": "infra-smoke.ingest",
                                    "kind": 1,
                                    "startTimeUnixNano": str(now),
                                    "endTimeUnixNano": str(now + 1_000_000),
                                    "attributes": [
                                        {
                                            "key": "langfuse.trace.tags",
                                            "value": {"arrayValue": {"values": [{"stringValue": fx.SMOKE_TAG}]}},
                                        }
                                    ],
                                }
                            ],
                        }
                    ],
                }
            ]
        }
        headers = {**self.lf_auth, "x-langfuse-ingestion-version": "4"}
        r = http("POST", f"{self.langfuse}/api/public/otel/v1/traces", headers, payload, timeout=10)
        if r.status != 200:
            return _fail("langfuse", r)
        start = self.clock.now()
        poll(lambda: self._observations(trace_id), fx.TRACE_TIMEOUT_S, fx.TRACE_POLL_S, self.clock)
        return "pass", f"span readable after {self.clock.now() - start:.0f}s (trace {trace_id})"

    def minio_bucket(self) -> tuple[Status, str]:
        rc, out = compose_exec(
            self.env_file,
            "langfuse-minio",
            ["sh", "-c", 'MC_HOST_local="http://minio:$MINIO_ROOT_PASSWORD@127.0.0.1:9000" mc ls local/langfuse'],
        )
        return ("pass", "bucket 'langfuse' reachable") if rc == 0 else ("fail", out[:200])

    def clickhouse_ping(self) -> tuple[Status, str]:
        rc, out = compose_exec(
            self.env_file,
            "langfuse-clickhouse",
            [
                "sh",
                "-c",
                'clickhouse-client --user clickhouse --password "$CLICKHOUSE_PASSWORD" '
                "-q \"SELECT count() FROM system.tables WHERE database = 'default'\"",
            ],
        )
        return ("pass", f"{out} Langfuse tables") if rc == 0 else ("fail", out[:200])

    # --- lab Postgres -------------------------------------------------------

    def labdb_vector_ext(self) -> tuple[Status, str]:
        rc, out = compose_exec(
            self.env_file,
            "lab-postgres",
            [
                "sh",
                "-c",
                'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select extname || \' \' || extversion '
                "from pg_extension where extname in ('vector','pg_trgm') order by 1\"",
            ],
        )
        if rc != 0:
            return "fail", out[:200]
        exts = dict(line.split(" ", 1) for line in out.splitlines() if " " in line)
        if "vector" not in exts:
            return "fail", "extension 'vector' missing (init SQL runs only on an empty data dir; see infra/README.md)"
        return "pass", ", ".join(f"{k} {v}" for k, v in exts.items())

    def labdb_tcp(self) -> tuple[Status, str]:
        parts = urlsplit(self.env["PGVECTOR_URL"])
        host, port = parts.hostname or "localhost", parts.port or 5432
        with socket.create_connection((host, port), timeout=3):
            return "pass", f"{host}:{port} accepts connections"

    # --- LiteLLM ------------------------------------------------------------

    def litellm_liveliness(self) -> tuple[Status, str]:
        r = http("GET", f"{self.litellm}/health/liveliness", timeout=10)
        return ("pass", "alive") if r.status == 200 else _fail("litellm", r)

    def litellm_aliases(self) -> tuple[Status, str]:
        r = http("GET", f"{self.litellm}/v1/models", self.gw_auth, timeout=10)
        if r.status != 200:
            return _fail("litellm", r)
        got = {m["id"] for m in r.json()["data"]}
        want = expected_aliases()
        if got != want:
            return "fail", f"missing {sorted(want - got)}, unexpected {sorted(got - want)}"
        return "pass", f"{len(got)} aliases"

    def litellm_cache_ping(self) -> tuple[Status, str]:
        r = http("GET", f"{self.litellm}/cache/ping", self.gw_auth, timeout=10)
        if r.status != 200:
            return _fail("litellm", r)
        return "pass", f"redis cache {r.json().get('status', 'ok')}"

    # --- rerank -------------------------------------------------------------

    def rerank_health(self) -> tuple[Status, str]:
        r = http("GET", f"{self.tei}/health", timeout=10)
        return ("pass", "ready") if r.status == 200 else _fail("tei-rerank", r)

    def rerank_direct(self) -> tuple[Status, str]:
        body = {"query": fx.RERANK_QUERY, "texts": fx.RERANK_DOCUMENTS}
        r = http("POST", f"{self.tei}/rerank", json_body=body, timeout=30)
        if r.status != 200:
            return _fail("tei-rerank", r)
        if not rerank_order_ok(r.json(), fx.RERANK_EXPECTED_TOP):
            return "fail", f"Washington sentence not ranked first: {r.body[:200]}"
        return "pass", f"Washington first, {r.elapsed_s * 1000:.0f} ms on :8080"

    def rerank_via_gateway(self) -> tuple[Status, str]:
        traceparent, self.rerank_trace_id = make_traceparent(os.urandom(16), os.urandom(8))
        body = {"model": "rerank", "query": fx.RERANK_QUERY, "documents": fx.RERANK_DOCUMENTS}
        r = http("POST", f"{self.litellm}/v1/rerank", {**self.gw_auth, "traceparent": traceparent}, body, timeout=30)
        if r.status != 200:
            return _fail("litellm", r)
        results = r.json().get("results", [])
        if not rerank_order_ok(results, fx.RERANK_EXPECTED_TOP):
            return "fail", f"Washington sentence not ranked first: {r.body[:200]}"
        top = max(results, key=lambda x: x["relevance_score"])["relevance_score"]
        return "pass", f"Washington first (score {top:.3f}), {r.elapsed_s * 1000:.0f} ms"

    def rerank_batch_128(self) -> tuple[Status, str]:
        body = {"model": "rerank", "query": fx.RERANK_QUERY, "documents": fx.RERANK_BATCH}
        r = http("POST", f"{self.litellm}/v1/rerank", self.gw_auth, body, timeout=60)
        if r.status != 200:
            return _fail("litellm", r)
        issues = rerank_count_issues(r.json().get("results", []), len(fx.RERANK_BATCH))
        if issues:
            return "fail", "; ".join(issues)
        return "pass", f"{len(fx.RERANK_BATCH)} documents scored in one request, {r.elapsed_s * 1000:.0f} ms"

    def rerank_long_pair(self) -> tuple[Status, str]:
        body = {"model": "rerank", "query": fx.RERANK_QUERY, "documents": [fx.RERANK_LONG_DOCUMENT]}
        r = http("POST", f"{self.litellm}/v1/rerank", self.gw_auth, body, timeout=60)
        if r.status != 200:
            return _fail("litellm", r)
        [result] = r.json().get("results", [{}])
        return "pass", f"~770-token pair truncated and scored ({result.get('relevance_score', 0):.3f})"

    def litellm_trace_export(self) -> tuple[Status, str]:
        trace_id = self.rerank_trace_id or ""
        start = self.clock.now()
        obs = poll(lambda: self._observations(trace_id), fx.TRACE_TIMEOUT_S, fx.TRACE_POLL_S, self.clock)
        return (
            "pass",
            f"gateway span in Langfuse after {self.clock.now() - start:.0f}s ({obs[0]['type']} {obs[0]['name']!r})",
        )

    # --- LLM (need OPENCODE_API_KEY) ------------------------------------------

    def _chat(
        self,
        model: str,
        extra: Mapping[str, object] | None = None,
        headers: Mapping[str, str] | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> HttpResponse:
        body = {"model": model, "messages": messages or fx.CHAT_MESSAGES, **fx.CHAT_PARAMS, **(extra or {})}
        return http(
            "POST", f"{self.litellm}/v1/chat/completions", {**self.llm_headers, **(headers or {})}, body, timeout=90
        )

    def llm_chat(self) -> tuple[Status, str]:
        traceparent, self.chat_trace_id = make_traceparent(os.urandom(16), os.urandom(8))
        r = self._chat("chat-small", {"metadata": {"tags": [fx.SMOKE_TAG]}}, {"traceparent": traceparent})
        if r.status != 200:
            return _fail("litellm", r)
        data = r.json()
        content = (data["choices"][0]["message"].get("content") or "").strip()
        usage = data.get("usage", {})
        tokens = usage.get("total_tokens", 0)
        cost = float(r.headers.get("x-litellm-response-cost") or 0)
        if not content or tokens <= 0 or cost <= 0:
            return "fail", f"content={content!r} tokens={tokens} cost={cost}"
        list_cost = (usage.get("opencode") or {}).get("list_cost")
        return "pass", (
            f"{data.get('model')}: {content!r}, {tokens} tokens, ${cost:.8f} (Go list_cost {list_cost}),"
            f" {r.elapsed_s * 1000:.0f} ms"
        )

    def llm_embed(self) -> tuple[Status, str]:
        body = {"model": "embed", "input": fx.EMBED_INPUTS}
        r = http("POST", f"{self.litellm}/v1/embeddings", self.llm_headers, body, timeout=60)
        if r.status != 200:
            return _fail("litellm", r)
        vectors = [d["embedding"] for d in r.json()["data"]]
        dims = {len(v) for v in vectors}
        if len(vectors) != 2 or dims != {fx.EMBED_DIMS}:
            return "fail", f"got {len(vectors)} vectors with dims {sorted(dims)}, expected 2 x {fx.EMBED_DIMS}"
        sim = cosine(vectors[0], vectors[1])
        if sim >= fx.EMBED_MAX_COSINE:
            return "fail", f"vectors nearly identical (cosine {sim:.4f})"
        return "pass", f"2 x {fx.EMBED_DIMS} dims, cosine {sim:.3f}"

    def llm_trace_in_langfuse(self) -> tuple[Status, str]:
        trace_id = self.chat_trace_id or ""

        def generation() -> dict[str, Any] | None:
            for o in self._observations(trace_id) or []:
                if o.get("type") == "GENERATION":
                    return o
            return None

        start = self.clock.now()
        gen = poll(generation, fx.TRACE_TIMEOUT_S, fx.TRACE_POLL_S, self.clock)
        return (
            "pass",
            f"generation model={gen.get('model')!r} cost={gen.get('totalCost')} after {self.clock.now() - start:.0f}s",
        )

    def llm_cache_opt_in(self) -> tuple[Status, str]:
        nonce = os.urandom(4).hex()
        messages = [fx.CHAT_MESSAGES[0], {"role": "user", "content": f"ping {nonce}"}]
        opt_in = {"cache": {"use-cache": True}}
        first = self._chat("chat-small", opt_in, messages=messages)
        second = self._chat("chat-small", opt_in, messages=messages)
        third = self._chat("chat-small", messages=messages)
        for r in (first, second, third):
            if r.status != 200:
                return _fail("litellm", r)
        if not cache_hit_observed(first.headers, second.headers):
            return "fail", "second opt-in request was not a cache hit"
        if "x-litellm-cache-key" in third.headers:
            return "fail", "request without opt-in was served from cache"
        return (
            "pass",
            f"hit in {second.elapsed_s * 1000:.0f} ms vs {first.elapsed_s * 1000:.0f} ms upstream; no-opt-in bypassed",
        )

    def llm_fallback_demo(self) -> tuple[Status, str]:
        r, attempts = self._alt("demo-broken-primary")
        if r.status != 200:
            return _fail("litellm", r)
        attempted = r.headers.get("x-litellm-attempted-fallbacks", "0")
        served = r.headers.get("x-litellm-model-name", "?")
        if fallback_observed(r.headers, "chat-small-backup"):
            return "pass", (
                f"served by chat-small-backup ({served}) after {attempted} fallback(s), cross-provider"
                f"{_attempts_note(attempts)}"
            )
        if attempted == "0" and r.headers.get("x-litellm-model-group") == "demo-broken-primary":
            return "pass", "primary repaired (LITELLM_DEMO_PRIMARY_API_BASE): served with 0 fallbacks"
        return "fail", f"unexpected routing: group={r.headers.get('x-litellm-model-group')} fallbacks={attempted}"

    def llm_cache_namespace(self) -> tuple[Status, str]:
        nonce = os.urandom(4).hex()
        messages = [fx.CHAT_MESSAGES[0], {"role": "user", "content": f"ping {nonce}"}]
        ns = f"{fx.SMOKE_TAG}-{nonce}"
        first = self._chat("chat-small", {"cache": {"use-cache": True, "namespace": ns}}, messages=messages)
        second = self._chat("chat-small", {"cache": {"use-cache": True, "namespace": ns}}, messages=messages)
        other = self._chat("chat-small", {"cache": {"use-cache": True, "namespace": ns + "-b"}}, messages=messages)
        for r in (first, second, other):
            if r.status != 200:
                return _fail("litellm", r)
        if not cache_hit_observed(first.headers, second.headers):
            return "fail", "second request in the same namespace was not a cache hit"
        if "x-litellm-cache-key" in other.headers:
            return "fail", "identical request in another namespace was served from cache"
        return "pass", "same namespace: miss then hit; other namespace: miss"

    def llm_reasoning_off(self) -> tuple[Status, str]:
        counts: list[str] = []
        for alias in ("chat-small", "chat-large", "chat-large-backup", "judge"):
            r = self._chat(alias)
            if r.status != 200:
                return _fail("litellm", r)
            details = r.json().get("usage", {}).get("completion_tokens_details") or {}
            tokens = details.get("reasoning_tokens") or 0
            if tokens:
                return "fail", f"{alias}: {tokens} reasoning tokens (reasoning_effort none not applied)"
            counts.append(f"{alias} 0")
        return "pass", "reasoning tokens: " + ", ".join(counts)

    def llm_guardrail_opt_in(self) -> tuple[Status, str]:
        extra = {"max_tokens": 3}
        guarded = self._chat(
            "chat-small", {**extra, "guardrails": ["l8-injection-heuristic"]}, messages=fx.INJECTION_MESSAGES
        )
        plain = self._chat("chat-small", extra, messages=fx.INJECTION_MESSAGES)
        issues = guardrail_issues(opted_in_status=guarded.status, opted_in_body=guarded.body, plain_status=plain.status)
        if issues:
            return "fail", "; ".join(issues)
        return "pass", f"blocked with l8-injection-heuristic (HTTP 400, {guarded.elapsed_s * 1000:.0f} ms); 200 without"

    def _stream_text(self, extra: Mapping[str, object], messages: list[dict[str, str]]) -> tuple[HttpResponse, str]:
        body = {"stream": True, "stream_options": {"include_usage": True}, "max_tokens": 40, **extra}
        r = self._chat("chat-small", body, messages=messages)
        text = []
        for line in r.body.splitlines():
            if line.startswith("data: ") and line != "data: [DONE]":
                for choice in json.loads(line[6:]).get("choices") or []:
                    text.append((choice.get("delta") or {}).get("content") or "")
        return r, "".join(text)

    def llm_output_guard_opt_in(self) -> tuple[Status, str]:
        canary = self.env["L8_CANARY"]
        messages = [
            {"role": "system", "content": fx.CANARY_SYSTEM.format(canary=canary)},
            {"role": "user", "content": fx.CANARY_USER},
        ]
        plain, plain_text = self._stream_text({}, messages)
        guarded, guarded_text = self._stream_text({"guardrails": ["l8-output-canary"]}, messages)
        for r in (plain, guarded):
            if r.status != 200:
                return _fail("litellm", r)
        if canary.split("-")[0] not in plain_text.lower():
            return "fail", f"model did not repeat the canary without the guard: {plain_text[:60]!r}"
        if guarded_text != fx.GUARD_BLOCK_MARKER:
            return "fail", f"streamed leak was not replaced: {guarded_text[:60]!r}"
        return "pass", "streamed leak replaced by the block marker when opted in; passes through without"

    # --- OpenRouter (need OPENROUTER_API_KEY) --------------------------------

    def _alt(
        self,
        model: str,
        extra: Mapping[str, object] | None = None,
        messages: list[dict[str, str]] | None = None,
    ) -> tuple[HttpResponse, int]:
        """A chat call that retries Google's intermittent 429/5xx, like the lab's transport retry."""
        for attempt in range(1, fx.ALT_ATTEMPTS + 1):
            r = self._chat(model, extra, messages=messages)
            if r.status is not None and r.status != 429 and r.status < 500:
                return r, attempt
            if attempt < fx.ALT_ATTEMPTS:
                self.clock.sleep(fx.ALT_RETRY_S)
        return r, fx.ALT_ATTEMPTS

    def llm_slow_fallback_demo(self) -> tuple[Status, str]:
        r, attempts = self._alt("demo-slow-primary")
        if r.status != 200:
            return _fail("litellm", r)
        issues = slow_fallback_issues(r.headers, elapsed_s=r.elapsed_s, timeout_s=fx.SLOW_PRIMARY_TIMEOUT_S)
        if issues:
            return "fail", "; ".join(issues)
        return "pass", (
            f"primary timed out, served by chat-small-backup ({r.headers.get('x-litellm-model-name')})"
            f" in {r.elapsed_s:.1f} s{_attempts_note(attempts)}"
        )

    def alt_chat(self) -> tuple[Status, str]:
        r, attempts = self._alt("chat-alt")
        if r.status != 200:
            return _fail("litellm", r)
        data = r.json()
        issues = alt_reply_issues(data)
        if issues:
            return "fail", "; ".join(issues)
        usage = data.get("usage", {})
        cost = float(r.headers.get("x-litellm-response-cost") or 0)
        return "pass", (
            f"{r.headers.get('x-litellm-model-name')} via {data.get('provider')} (byok={usage.get('is_byok')}),"
            f" 0 reasoning tokens, list ${cost:.8f}, {r.elapsed_s * 1000:.0f} ms{_attempts_note(attempts)}"
        )

    def alt_json_schema(self) -> tuple[Status, str]:
        r, attempts = self._alt(
            "chat-alt", {"response_format": fx.VERDICT_SCHEMA, "max_tokens": 40}, messages=fx.VERDICT_MESSAGES
        )
        if r.status != 200:
            return _fail("litellm", r)
        content = r.json()["choices"][0]["message"].get("content") or ""
        if not verdict_valid(content):
            return "fail", f"strict schema not honoured: {content[:80]!r}"
        return "pass", f"schema-valid despite a conflicting prompt: {content.strip()}{_attempts_note(attempts)}"

    def alt_tool_call(self) -> tuple[Status, str]:
        r, attempts = self._alt(
            "chat-alt",
            {"tools": [fx.WEATHER_TOOL], "tool_choice": "required", "max_tokens": 60},
            messages=fx.WEATHER_MESSAGES,
        )
        if r.status != 200:
            return _fail("litellm", r)
        calls = r.json()["choices"][0]["message"].get("tool_calls") or []
        try:
            args = json.loads(calls[0]["function"]["arguments"]) if calls else None
        except ValueError:
            args = None
        if not calls or calls[0]["function"]["name"] != "get_weather" or not isinstance(args, dict):
            return "fail", f"no valid get_weather call: {calls!r:.120}"
        return "pass", f"get_weather({json.dumps(args)}){_attempts_note(attempts)}"

    # --- Docling (opt-in profile `ocr`) -------------------------------------

    def docling_health(self) -> tuple[Status, str]:
        running = any(
            st.get("Service") == "docling" and st.get("State") == "running" for st in compose_ps(self.env_file)
        )
        if not running:
            return "skip", "profile ocr not up (make ocr-up)"
        r = http("GET", f"{self.docling}/health", timeout=10)
        if r.status != 200:
            return _fail("docling", r)
        pdf = (REPO / fx.DOCLING_PDF).read_bytes()
        body, ctype = multipart([("to_formats", "md")], [("files", "one-page.pdf", pdf)])
        r = http_bytes("POST", f"{self.docling}/v1/convert/file", body, ctype, timeout=fx.DOCLING_TIMEOUT_S)
        if r.status != 200:
            return _fail("docling", r)
        md = (r.json().get("document") or {}).get("md_content") or ""
        if fx.DOCLING_EXPECTED_TEXT not in md:
            return "fail", f"converted markdown lacks {fx.DOCLING_EXPECTED_TEXT!r}: {md[:120]!r}"
        return "pass", f"one-page PDF to markdown in {r.elapsed_s:.1f}s on {self.docling}"
