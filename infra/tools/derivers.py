"""Layer 1: pure rules for the infra preflight and smoke test. No I/O."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

Level = Literal["error", "warning"]
Mode = Literal["local", "vps"]
Status = Literal["pass", "fail", "skip"]

NO_KEY_REASON = "OPENCODE_API_KEY not set"
NO_OPENROUTER_KEY_REASON = "OPENROUTER_API_KEY not set"
KEY_REASONS: Mapping[str, str] = {
    "OPENCODE_API_KEY": NO_KEY_REASON,
    "OPENROUTER_API_KEY": NO_OPENROUTER_KEY_REASON,
    "L8_CANARY": "L8_CANARY not set",
}
OPENROUTER_PROVIDER = "Google AI Studio"  # decisions.md: pinned BYOK provider
LAB_DB_HOST_PORT = 5433
HOST_PORTS = (3000, 3030, 4000, 5433, 8080, 9090)

REQUIRED_VARS: tuple[str, ...] = (
    "OPENCODE_BASE_URL",
    "LITELLM_MASTER_KEY",
    "LITELLM_BASE_URL",
    "LITELLM_CACHE_REDIS_PASSWORD",
    "LITELLM_DEMO_PRIMARY_API_BASE",
    "LANGFUSE_HOST",
    "LANGFUSE_BASE_URL",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_PUBLIC_URL",
    "LANGFUSE_NEXTAUTH_SECRET",
    "LANGFUSE_SALT",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_DB_PASSWORD",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_REDIS_PASSWORD",
    "LANGFUSE_MINIO_PASSWORD",
    "LANGFUSE_MINIO_PUBLIC_URL",
    "LANGFUSE_INIT_ORG_ID",
    "LANGFUSE_INIT_PROJECT_ID",
    "LANGFUSE_INIT_USER_EMAIL",
    "LANGFUSE_INIT_USER_PASSWORD",
    "LAB_POSTGRES_USER",
    "LAB_POSTGRES_PASSWORD",
    "LAB_POSTGRES_DB",
    "PGVECTOR_URL",
    "TEI_RERANK_MODEL",
    "INFRA_ENV",
)

VPS_REQUIRED_VARS: tuple[str, ...] = ("INFRA_DOMAIN", "ACME_EMAIL")

# Local-dev defaults shipped in .env.example. VPS mode refuses every one of them.
LOCAL_DEFAULT_SECRETS: Mapping[str, str] = {
    "LITELLM_MASTER_KEY": "sk-local-dev",
    "LITELLM_CACHE_REDIS_PASSWORD": "local-dev-cache",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-local-dev-0000",
    "LANGFUSE_SECRET_KEY": "sk-lf-local-dev-0000",
    "LANGFUSE_NEXTAUTH_SECRET": "local-dev-nextauth-secret",
    "LANGFUSE_SALT": "local-dev-salt",
    "LANGFUSE_ENCRYPTION_KEY": "0" * 64,
    "LANGFUSE_DB_PASSWORD": "local-dev-langfuse-db",
    "LANGFUSE_CLICKHOUSE_PASSWORD": "local-dev-clickhouse",
    "LANGFUSE_REDIS_PASSWORD": "local-dev-redis",
    "LANGFUSE_MINIO_PASSWORD": "local-dev-minio-secret",
    "LANGFUSE_INIT_USER_PASSWORD": "local-dev-password",
    "LAB_POSTGRES_PASSWORD": "lab",
}

_HEX64 = re.compile(r"[0-9a-fA-F]{64}")


@dataclass(frozen=True)
class Issue:
    level: Level
    var: str
    message: str
    fix: str


@dataclass(frozen=True)
class CheckSpec:
    id: str
    needs: tuple[str, ...] = ()
    requires_keys: tuple[str, ...] = ()
    health: bool = False
    skip_reason: str | None = None


@dataclass(frozen=True)
class CheckResult:
    id: str
    status: Status
    duration_s: float = 0.0
    detail: str = ""


@dataclass(frozen=True)
class Diagnosis:
    message: str
    fix: str


@dataclass(frozen=True)
class Summary:
    lines: list[str] = field(default_factory=list)
    exit_code: int = 0


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse `KEY=VALUE` lines. No variable expansion; the last duplicate wins."""
    env: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        env[key] = value
    return env


def _error(var: str, message: str, fix: str) -> Issue:
    return Issue("error", var, message, fix)


def _check_pgvector_url(env: Mapping[str, str]) -> list[Issue]:
    url = env.get("PGVECTOR_URL", "")
    if not url:
        return []
    parts = urlsplit(url)
    if parts.scheme not in ("postgresql", "postgres"):
        return [
            _error("PGVECTOR_URL", "must be a postgresql:// URL", "use postgresql://USER:PASSWORD@localhost:5433/DB")
        ]
    expected = {
        "user": env.get("LAB_POSTGRES_USER", ""),
        "password": env.get("LAB_POSTGRES_PASSWORD", ""),
        "db": env.get("LAB_POSTGRES_DB", ""),
    }
    actual = {"user": parts.username or "", "password": parts.password or "", "db": parts.path.lstrip("/")}
    try:
        port = parts.port
    except ValueError:
        port = None
    issues: list[Issue] = []
    if port != LAB_DB_HOST_PORT:
        issues.append(
            _error(
                "PGVECTOR_URL",
                f"port is {port}, but lab-postgres is published on {LAB_DB_HOST_PORT}",
                f"set the port in PGVECTOR_URL to {LAB_DB_HOST_PORT}",
            )
        )
    mismatched = [k for k, v in expected.items() if v and actual[k] != v]
    if mismatched:
        issues.append(
            _error(
                "PGVECTOR_URL",
                f"{', '.join(mismatched)} disagree with LAB_POSTGRES_*",
                "make PGVECTOR_URL match LAB_POSTGRES_USER, LAB_POSTGRES_PASSWORD and LAB_POSTGRES_DB",
            )
        )
    return issues


def validate_env(env: Mapping[str, str], mode: Mode) -> list[Issue]:
    """Every configuration problem in one pass, so the author fixes them all at once."""
    issues: list[Issue] = []
    present = {k for k, v in env.items() if v.strip()}

    for var in REQUIRED_VARS:
        if var not in present:
            issues.append(_error(var, "is missing or empty", f"set {var} in .env (see .env.example)"))

    prefixes = {
        "LANGFUSE_PUBLIC_KEY": "pk-lf-",
        "LANGFUSE_SECRET_KEY": "sk-lf-",
        "LITELLM_MASTER_KEY": "sk-",
    }
    for var, prefix in prefixes.items():
        if var in present and not env[var].startswith(prefix):
            issues.append(_error(var, f"must start with {prefix!r}", f"use a value like {prefix}..."))

    if "LANGFUSE_ENCRYPTION_KEY" in present and not _HEX64.fullmatch(env["LANGFUSE_ENCRYPTION_KEY"]):
        issues.append(
            _error(
                "LANGFUSE_ENCRYPTION_KEY",
                "must be exactly 64 hex characters",
                "generate one with `openssl rand -hex 32`",
            )
        )

    issues.extend(_check_pgvector_url(env))

    if {"LANGFUSE_HOST", "LANGFUSE_BASE_URL"} <= present and env["LANGFUSE_HOST"] != env["LANGFUSE_BASE_URL"]:
        issues.append(
            _error(
                "LANGFUSE_BASE_URL",
                "differs from LANGFUSE_HOST (LiteLLM reads one, the Langfuse SDK the other)",
                "set both to the same URL",
            )
        )

    if env.get("INFRA_ENV", "local") not in ("local", "vps"):
        issues.append(_error("INFRA_ENV", "must be 'local' or 'vps'", "set INFRA_ENV=local"))

    if mode == "vps":
        for var, default in LOCAL_DEFAULT_SECRETS.items():
            if env.get(var) == default:
                issues.append(
                    _error(var, "still has its local-dev default", "regenerate it with infra/scripts/gen-secrets.sh")
                )
        if "LANGFUSE_PUBLIC_URL" in present and not env["LANGFUSE_PUBLIC_URL"].startswith("https://"):
            issues.append(
                _error("LANGFUSE_PUBLIC_URL", "must be https:// on a VPS", "set it to https://langfuse.<INFRA_DOMAIN>")
            )
        for var in VPS_REQUIRED_VARS:
            if var not in present:
                issues.append(_error(var, "is required in vps mode", f"set {var} in .env"))

    if "OPENCODE_API_KEY" not in present:
        issues.append(
            Issue(
                "warning",
                "OPENCODE_API_KEY",
                "is empty: LLM checks will be skipped",
                "paste your OpenCode key into .env",
            )
        )
    if "OPENROUTER_API_KEY" not in present:
        issues.append(
            Issue(
                "warning",
                "OPENROUTER_API_KEY",
                "is empty: OpenRouter checks will be skipped (chat-alt, chat-small-backup, lesson-8 fallback)",
                "paste your OpenRouter key into .env",
            )
        )
    return issues


SMOKE_CHECKS: tuple[CheckSpec, ...] = (
    CheckSpec("docker.services_healthy", health=True),
    CheckSpec("langfuse.health", health=True),
    CheckSpec("langfuse.worker_health", health=True),
    CheckSpec("langfuse.auth", needs=("langfuse.health",)),
    CheckSpec("langfuse.ingest_roundtrip", needs=("langfuse.auth",)),
    CheckSpec("minio.bucket"),
    CheckSpec("clickhouse.ping", health=True),
    CheckSpec("labdb.vector_ext"),
    CheckSpec("labdb.tcp", health=True),
    CheckSpec("litellm.liveliness", health=True),
    CheckSpec("litellm.aliases", needs=("litellm.liveliness",)),
    CheckSpec("litellm.cache_ping", needs=("litellm.liveliness",)),
    CheckSpec("rerank.health", health=True),
    CheckSpec("rerank.direct", needs=("rerank.health",)),
    CheckSpec("rerank.via_gateway", needs=("litellm.aliases", "rerank.health")),
    CheckSpec("litellm.trace_export", needs=("rerank.via_gateway", "langfuse.auth")),
    CheckSpec("rerank.batch_128", needs=("rerank.via_gateway",)),
    CheckSpec("rerank.long_pair", needs=("rerank.via_gateway",)),
    CheckSpec("llm.chat", needs=("litellm.aliases",), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.embed", needs=("litellm.aliases",), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.trace_in_langfuse", needs=("llm.chat", "langfuse.auth"), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.cache_opt_in", needs=("llm.chat", "litellm.cache_ping"), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.cache_namespace", needs=("llm.cache_opt_in",), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.reasoning_off", needs=("llm.chat",), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.guardrail_opt_in", needs=("llm.chat",), requires_keys=("OPENCODE_API_KEY",)),
    CheckSpec("llm.output_guard_opt_in", needs=("llm.chat",), requires_keys=("OPENCODE_API_KEY", "L8_CANARY")),
    CheckSpec("alt.chat", needs=("litellm.aliases",), requires_keys=("OPENROUTER_API_KEY",)),
    CheckSpec("alt.json_schema", needs=("alt.chat",), requires_keys=("OPENROUTER_API_KEY",)),
    CheckSpec("alt.tool_call", needs=("alt.chat",), requires_keys=("OPENROUTER_API_KEY",)),
    # The primary is unreachable on purpose, so only the OpenRouter backup needs a key.
    CheckSpec("llm.fallback_demo", needs=("litellm.aliases",), requires_keys=("OPENROUTER_API_KEY",)),
    CheckSpec("llm.slow_fallback_demo", needs=("litellm.aliases",), requires_keys=("OPENROUTER_API_KEY",)),
    # Skips at run time unless the opt-in `ocr` profile is up (make ocr-up).
    CheckSpec("docling.health"),
)


def plan_checks(env: Mapping[str, str], *, health_only: bool = False) -> list[CheckSpec]:
    """Ordered check plan. A check whose provider key is empty is planned as a skip, never dropped."""
    plan: list[CheckSpec] = []
    for spec in SMOKE_CHECKS:
        if health_only and not spec.health:
            continue
        missing = [k for k in spec.requires_keys if not env.get(k, "").strip()]
        if missing:
            spec = CheckSpec(spec.id, spec.needs, spec.requires_keys, spec.health, KEY_REASONS[missing[0]])
        plan.append(spec)
    return plan


def classify_http_failure(service: str, status: int | None, body: str) -> Diagnosis:
    """Turn a failed call into a message the author can act on."""
    text = body.lower()
    if status is None:
        return Diagnosis(
            f"{service} is not reachable (connection refused or timed out)",
            f"service not running; see `make infra-logs SERVICE={service}`",
        )
    if service.startswith("langfuse") and status == 401:
        return Diagnosis(
            "Langfuse rejected the keys in .env.",
            "Langfuse only creates keys on first start; run `make infra-reset` or paste the UI keys into .env.",
        )
    if service == "litellm":
        # Without a database, LiteLLM answers an unknown bearer key with 400 "No connected db." (spike V5).
        if "no_db_connection" in text or "no connected db" in text or "virtual key" in text:
            return Diagnosis(
                "LiteLLM rejected LITELLM_MASTER_KEY.",
                "use the LITELLM_MASTER_KEY the gateway started with (make infra-up)",
            )
        # OpenCode Go checks the session header before the key (spike V8).
        if "missingsessionid" in text or "missing x-opencode-session" in text:
            return Diagnosis(
                "OpenCode Go rejected a request without an x-opencode-session header.",
                "send x-opencode-session on every call; the alias must be listed in "
                "forward_client_headers_to_llm_api in infra/litellm/config.yaml",
            )
        if (status == 401 or "authenticationerror" in text) and "openrouterexception" in text:
            return Diagnosis(
                "OpenRouter rejected OPENROUTER_API_KEY.",
                "check the key at openrouter.ai/settings/keys, then run `make infra-up`",
            )
        if status == 401 or "authenticationerror" in text:
            return Diagnosis(
                "OpenCode rejected OPENCODE_API_KEY.", "check the key in the OpenCode Console, then run `make infra-up`"
            )
        if status == 400 and "invalid model name" in text:
            return Diagnosis(
                "Alias not in infra/litellm/config.yaml.", "add the alias to model_list or fix the model name"
            )
    return Diagnosis(f"{service} returned HTTP {status}: {body[:200]}", f"see `make infra-logs SERVICE={service}`")


def make_traceparent(random16: bytes, random8: bytes) -> tuple[str, str]:
    """W3C traceparent header plus the 32-hex trace id Langfuse will index it under."""
    if len(random16) != 16 or len(random8) != 8:
        raise ValueError("traceparent needs 16 bytes of trace id and 8 bytes of span id")
    if not any(random16) or not any(random8):
        raise ValueError("W3C forbids all-zero trace or span ids")
    trace_id = random16.hex()
    return f"00-{trace_id}-{random8.hex()}-01", trace_id


def rerank_order_ok(results: Sequence[Mapping[str, object]], expected_top_index: int) -> bool:
    """The known relevant document scores highest, whatever order the server returns."""
    scored: list[tuple[float, object]] = []
    for r in results:
        score = r.get("relevance_score", r.get("score"))
        if isinstance(score, (int, float)):
            scored.append((float(score), r.get("index")))
    if not scored:
        return False
    return max(scored, key=lambda pair: pair[0])[1] == expected_top_index


def _header(headers: Mapping[str, str], name: str) -> str | None:
    for key, value in headers.items():
        if key.lower() == name:
            return value
    return None


def cache_hit_observed(first_headers: Mapping[str, str], second_headers: Mapping[str, str]) -> bool:
    """The repeat request was served from cache and the original was not."""
    return bool(_header(second_headers, "x-litellm-cache-key")) and not _header(first_headers, "x-litellm-cache-key")


def slow_fallback_issues(headers: Mapping[str, str], *, elapsed_s: float, timeout_s: float) -> list[str]:
    """A hanging primary: the backup served, after a fallback, and only once the timeout had passed."""
    if not fallback_observed(headers, "chat-small-backup"):
        group = _header(headers, "x-litellm-model-group")
        attempted = _header(headers, "x-litellm-attempted-fallbacks") or "0"
        return [f"not served by chat-small-backup after a fallback (group {group}, fallbacks {attempted})"]
    if elapsed_s < timeout_s:
        return [f"answered in {elapsed_s:.2f} s: the primary was refused, not timed out (need >= {timeout_s:.1f} s)"]
    return []


def guardrail_issues(*, opted_in_status: int | None, opted_in_body: str, plain_status: int | None) -> list[str]:
    """The guardrail blocks the known phrase when the request lists it, and only then."""
    issues: list[str] = []
    if opted_in_status != 400 or "blocked" not in opted_in_body:
        issues.append(f"opted-in request was not blocked (HTTP {opted_in_status})")
    if plain_status != 200:
        issues.append(f"request without the guardrail failed too (HTTP {plain_status}): the guardrail is not opt-in")
    return issues


def rerank_count_issues(results: Sequence[Mapping[str, object]], documents: int) -> list[str]:
    indexes = {r.get("index") for r in results}
    if len(results) != documents or indexes != set(range(documents)):
        return [f"{len(results)} scores for {documents} documents"]
    return []


def alt_reply_issues(body: Mapping[str, object]) -> list[str]:
    """What is wrong with a non-streamed OpenRouter reply: content, pinned provider, reasoning off."""
    issues: list[str] = []
    choices = body.get("choices")
    message = choices[0].get("message", {}) if isinstance(choices, list) and choices else {}
    if not (message.get("content") or "").strip():
        issues.append("empty content")
    if body.get("provider") != OPENROUTER_PROVIDER:
        issues.append(f"provider {body.get('provider')!r}, expected {OPENROUTER_PROVIDER!r}")
    usage = body.get("usage")
    details = usage.get("completion_tokens_details") if isinstance(usage, Mapping) else None
    reasoning = details.get("reasoning_tokens", 0) if isinstance(details, Mapping) else 0
    if reasoning:
        issues.append(f"{reasoning} reasoning tokens (reasoning must be off)")
    return issues


def verdict_valid(content: str) -> bool:
    """`content` satisfies the smoke's strict schema: exactly {"answer": "yes" | "no"}."""
    try:
        obj = json.loads(content)
    except ValueError:
        return False
    return isinstance(obj, dict) and set(obj) == {"answer"} and obj["answer"] in ("yes", "no")


def fallback_observed(headers: Mapping[str, str], expected_served_alias: str) -> bool:
    """The gateway fell back at least once and the backup alias served the answer."""
    try:
        attempted = int(_header(headers, "x-litellm-attempted-fallbacks") or "0")
    except ValueError:
        return False
    return attempted >= 1 and _header(headers, "x-litellm-model-group") == expected_served_alias


def summarize(results: Iterable[CheckResult], preflight_issues: Sequence[Issue] = ()) -> Summary:
    """Report lines plus exit code: 0 ok (skips allowed), 1 any failure, 2 configuration error."""
    errors = [i for i in preflight_issues if i.level == "error"]
    lines = [f"{i.level.upper():7} {i.var}: {i.message}. Fix: {i.fix}" for i in preflight_issues]
    if errors:
        lines.append(f"{len(errors)} preflight error(s); nothing was checked or started.")
        return Summary(lines, 2)

    results = list(results)
    for r in results:
        lines.append(f"{r.status.upper():5} {r.id:26} {r.duration_s:6.2f}s  {r.detail}".rstrip())
    failed = [r for r in results if r.status == "fail"]
    skipped = [r for r in results if r.status == "skip"]
    no_key = [r for r in skipped if r.detail in KEY_REASONS.values()]

    if skipped:
        lines.append("")
        for r in skipped:
            lines.append(f"SKIP  {r.id:26} {r.detail}")
    for var, reason in KEY_REASONS.items():
        count = sum(r.detail == reason for r in no_key)
        if count:
            lines.append(f"{count} LLM checks skipped: {var} is empty in .env.")
    if failed:
        lines.append(f"{len(failed)} check(s) failed: {', '.join(r.id for r in failed)}.")
        return Summary(lines, 1)
    if no_key:
        lines.append("All checks that could run passed. Add the missing key(s) and re-run `make infra-smoke`.")
    else:
        lines.append(f"All {len(results) - len(skipped)} checks passed.")
    return Summary(lines, 0)


LONG_RUNNING_SERVICES: tuple[str, ...] = (
    "langfuse-web",
    "langfuse-worker",
    "langfuse-postgres",
    "langfuse-clickhouse",
    "langfuse-redis",
    "langfuse-minio",
    "lab-postgres",
    "litellm",
    "litellm-cache",
    "tei-rerank",
)
ONE_SHOT_SERVICES: tuple[str, ...] = ("init-perms", "tei-model-fetch")


def services_health_issues(states: Sequence[Mapping[str, object]]) -> list[str]:
    """Problems in `docker compose ps -a --format json` rows: long-running must be healthy, one-shots exit 0."""
    by_service = {str(s.get("Service")): s for s in states}
    issues: list[str] = []
    for name in LONG_RUNNING_SERVICES:
        s = by_service.get(name)
        if s is None:
            issues.append(f"{name}: not created")
        elif s.get("State") != "running":
            issues.append(f"{name}: {s.get('State')}")
        elif s.get("Health") != "healthy":
            issues.append(f"{name}: {s.get('Health') or 'no healthcheck'}")
    for name in ONE_SHOT_SERVICES:
        s = by_service.get(name)
        if s is not None and (s.get("State") != "exited" or s.get("ExitCode") != 0):
            issues.append(f"{name}: {s.get('State')} (exit {s.get('ExitCode')})")
    return issues


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)
    return dot / norm if norm else 0.0


def expected_aliases() -> frozenset[str]:
    return frozenset(
        {
            "chat-small",
            "chat-small-backup",
            "chat-alt",
            "chat-large",
            "chat-large-backup",
            "judge",
            "embed",
            "rerank",
            "chat-resilient",
            "demo-broken-primary",
            "demo-slow-primary",
        }
    )
