"""`lab doctor`: what works, what is missing, and what each gap blocks (spec §6.1).

Default checks are free (no tokens). `--probe` sends one tiny paid request per chat alias
through the budget guard, records it in the ledger as `doctor`, and reports per-alias
capabilities (usage in the stream, seed, strict json_schema).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import httpx

from lab.adapters.clock import SystemClock
from lab.adapters.dataset_lock import TomlDatasetLock
from lab.adapters.git import GitCli
from lab.adapters.litellm_gateway import GatewayRequestError, LiteLLMGateway
from lab.adapters.opencode_usage import OpenCodeUsage, UsageUnavailableError
from lab.adapters.settings import Settings
from lab.adapters.spend_ledger import JsonlSpendLedger
from lab.domain.budget import Abort, budget_decision, ledger_total
from lab.domain.cost import call_cost, price_of
from lab.domain.datasets import source_key
from lab.domain.models import upstream_id
from lab.domain.types import ChatRequest, Message, SpendEntry, Usage
from lab.lesson_api import dataset_infos
from lab.lessons import EXAMPLES, REGISTRY
from lab.orchestration.context import merge_extras
from lab.ports import GATEWAY_SESSION, SpendLedger, TransportError

type Status = Literal["ok", "warn", "fail", "skip"]

OFFLINE_NOTE = "`lab run <lesson> --fake` and `--offline` (cassettes) still work"


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    detail: str


@dataclass
class DoctorReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, name: str, status: Status, detail: str) -> None:
        self.checks.append(Check(name, status, detail))

    @property
    def exit_code(self) -> int:
        return 3 if any(c.status == "fail" for c in self.checks) else 0


async def _get(http: httpx.AsyncClient, url: str, **kw: object) -> httpx.Response | str:
    try:
        return await http.get(url, timeout=5, **kw)  # type: ignore[arg-type]
    except httpx.HTTPError as exc:
        return f"{type(exc).__name__}: {exc}"


def _local(s: Settings, r: DoctorReport) -> None:
    unpriced = sorted(
        {a.expected_upstream for a in s.models.aliases.values()} - set(s.pricing.models)
    )
    r.add(
        "pricing",
        "fail" if unpriced else "ok",
        f"no price for {', '.join(unpriced)}"
        if unpriced
        else f"pricing.toml {s.pricing.version} covers every alias",
    )
    spent = ledger_total(JsonlSpendLedger(s.paths.ledger).entries())
    left = s.lab.total_max_usd - spent
    r.add(
        "budget",
        "ok" if left > 0 else "fail",
        f"spent US$ {spent:.4f} of US$ {s.lab.total_max_usd:.2f}; per run US$ {s.lab.max_usd:.2f}",
    )
    git = GitCli(s.paths.repo)
    head = git.head_commit()
    if head is None:
        r.add("git", "warn", "no git commit found: live runs would be marked dirty")
    elif git.is_dirty():
        r.add("git", "warn", "lab/ or contract/ has uncommitted changes: live runs block E4")
    else:
        r.add("git", "ok", f"clean at {head[:7]}")
    locked = TomlDatasetLock(s.paths.datasets_lock).read()
    for lesson in [*REGISTRY.values(), *EXAMPLES.values()]:
        infos = [i for i in dataset_infos(lesson.dataset) if i.files]
        if not infos:
            r.add(f"dataset {lesson.id}", "ok", "inline dataset")
            continue
        for n, info in enumerate(infos):
            entry = locked.get(source_key(info.hf_repo, info.url))
            ok = entry is not None and entry.revision == info.revision
            r.add(
                f"dataset {lesson.id}" + (f" ({info.name})" if n else ""),
                "ok" if ok else "warn",
                f"locked at {info.revision[:12]}"
                if ok
                else f"not locked: run `lab datasets lock {lesson.id}`",
            )
    if s.env.opencode_api_key:
        r.add(
            "provider key", "ok", "OPENCODE_API_KEY is set (gateway; the lab reads /v1/usage only)"
        )
    else:
        r.add(
            "provider key",
            "warn",
            f"OPENCODE_API_KEY is empty: live runs and probes cannot reach a model; {OFFLINE_NOTE}",
        )
    openrouter = sorted(a for a, c in s.models.aliases.items() if c.provider == "openrouter")
    if s.env.openrouter_api_key:
        r.add("openrouter key", "ok", "OPENROUTER_API_KEY is set (used by the gateway only)")
    else:
        r.add(
            "openrouter key",
            "skip",
            f"OPENROUTER_API_KEY is empty: {', '.join(openrouter)} are skipped by probes"
            " and fail live",
        )


def _missing_key(s: Settings, alias: str) -> str | None:
    """The empty provider key an alias needs, if any."""
    if s.models.aliases[alias].provider == "openrouter":
        return None if s.env.openrouter_api_key else "OPENROUTER_API_KEY"
    return None if s.env.opencode_api_key else "OPENCODE_API_KEY"


async def _gateway(s: Settings, http: httpx.AsyncClient, r: DoctorReport) -> bool:
    e = s.env
    if not e.litellm_base_url or not e.litellm_master_key:
        r.add("gateway", "fail", f"LITELLM_BASE_URL / LITELLM_MASTER_KEY not set; {OFFLINE_NOTE}")
        return False
    base = e.litellm_base_url.rstrip("/")
    resp = await _get(http, f"{base}/health/liveliness")
    if isinstance(resp, str) or resp.status_code >= 400:
        why = resp if isinstance(resp, str) else f"HTTP {resp.status_code}"
        r.add(
            "gateway",
            "fail",
            f"LiteLLM at {base} unreachable ({why}): start infra (`make infra-up`); {OFFLINE_NOTE}",
        )
        return False
    r.add("gateway", "ok", f"LiteLLM reachable at {base}")
    gw = LiteLLMGateway(
        base_url=base,
        api_key=e.litellm_master_key,
        clock=SystemClock(),
        timeout_s=5,
        http_client=http,
    )
    try:
        infos = {m.alias: m for m in await gw.model_info()}
    except httpx.HTTPError as exc:
        r.add("aliases", "fail", f"/model/info failed: {exc}")
        return False
    bad: list[str] = []
    for alias, cfg in s.models.aliases.items():
        info = infos.get(alias)
        if info is None:
            bad.append(f"{alias} missing")
            continue
        served = upstream_id(info.litellm_model)
        if served != cfg.expected_upstream:
            bad.append(f"{alias} -> {served} (models.toml: {cfg.expected_upstream})")
            continue
        price = s.pricing.models.get(served)
        listed = info.input_cost_per_token
        if (
            price is not None
            and listed is not None
            and abs(listed * 1e6 - price.input_per_mtok) > 1e-9
        ):
            bad.append(f"{alias} input price differs from pricing.toml")
    r.add(
        "aliases",
        "fail" if bad else "ok",
        "; ".join(bad) if bad else f"{len(s.models.aliases)} aliases match models.toml",
    )
    return not bad


async def _langfuse(s: Settings, http: httpx.AsyncClient, r: DoctorReport) -> None:
    e = s.env
    base = e.langfuse_base_url or e.langfuse_host
    if not (e.langfuse_public_key and e.langfuse_secret_key and base):
        r.add("langfuse", "warn", "keys not set: runs work, traces and trace_url are skipped")
        return
    resp = await _get(
        http,
        f"{base.rstrip('/')}/api/public/projects",
        auth=(e.langfuse_public_key, e.langfuse_secret_key),
    )
    if isinstance(resp, str) or resp.status_code >= 400:
        why = resp if isinstance(resp, str) else f"HTTP {resp.status_code}"
        r.add("langfuse", "warn", f"{base} not usable ({why}): runs work without traces")
        return
    public = e.langfuse_public_url or ""
    note = (
        "" if public.startswith("https://") else " (trace_url needs an https LANGFUSE_PUBLIC_URL)"
    )
    r.add("langfuse", "ok", f"authenticated at {base}{note}")


async def _services(s: Settings, http: httpx.AsyncClient, r: DoctorReport) -> None:
    if not s.env.pgvector_url:
        r.add("pgvector", "skip", "PGVECTOR_URL not set (only retrieval lessons need it)")
    elif importlib.util.find_spec("psycopg") is None:
        r.add(
            "pgvector",
            "warn",
            "install the retrieval extra: `uv sync --project lab --extra retrieval`",
        )
    else:
        try:
            import psycopg

            conn = await psycopg.AsyncConnection.connect(s.env.pgvector_url, connect_timeout=3)
            await conn.close()
            r.add("pgvector", "ok", "lab Postgres reachable")
        except Exception as exc:
            r.add(
                "pgvector",
                "warn",
                f"unreachable ({type(exc).__name__}); retrieval lessons fall back to memory",
            )
    if s.lab.rerank_provider != "tei":
        r.add("tei", "skip", f"rerank_provider = {s.lab.rerank_provider}")
    elif not s.env.tei_rerank_url:
        r.add("tei", "fail", "rerank_provider = tei but TEI_RERANK_URL is not set")
    else:
        resp = await _get(http, f"{s.env.tei_rerank_url.rstrip('/')}/health")
        ok = not isinstance(resp, str) and resp.status_code < 400
        r.add("tei", "ok" if ok else "fail", "TEI reachable" if ok else "TEI unreachable")
    if not s.env.docling_url:
        r.add("docling.health", "skip", "DOCLING_URL not set (make ocr-up for lessons 3 and 9)")
    else:
        resp = await _get(http, f"{s.env.docling_url.rstrip('/')}/health")
        ok = not isinstance(resp, str) and resp.status_code < 400
        r.add(
            "docling.health",
            "ok" if ok else "fail",
            f"docling-serve at {s.env.docling_url}" if ok else "docling unreachable; make ocr-up",
        )


async def _opencode_usage(s: Settings, http: httpx.AsyncClient, r: DoctorReport) -> None:
    """OpenCode Go allowance (free GET): a `rate-limited` window stops every live run."""
    if not s.env.opencode_api_key:
        r.add("opencode.usage", "skip", "OPENCODE_API_KEY not set")
        return
    try:
        usage = await OpenCodeUsage(s.env.opencode_api_key, http=http).read()
    except UsageUnavailableError as exc:
        r.add("opencode.usage", "warn", f"cannot read the Go allowance ({exc})")
        return
    spent = usage.exhausted()
    if spent is not None:
        r.add(
            "opencode.usage",
            "fail",
            f"{usage.describe()}: live runs stop until the {spent.name} window resets",
        )
    elif usage.near_limit():
        r.add("opencode.usage", "warn", f"{usage.describe()}: pace judge-heavy lessons")
    else:
        r.add("opencode.usage", "ok", usage.describe())


PROBE_MAX_TOKENS = 16


@dataclass
class _ProbeSpend:
    s: Settings
    ledger: SpendLedger
    clock: Callable[[], dt.datetime]
    spent: float = 0.0

    def refused(self, worst_usd: float) -> str | None:
        total = ledger_total(self.ledger.entries())
        decision = budget_decision(worst_usd, self.spent, total, self.s.lab.limits())
        return decision.reason if isinstance(decision, Abort) else None

    def charge(self, alias: str, usage: Usage, served: str, expected: str) -> None:
        model = served if served in self.s.pricing.models else expected
        usd = call_cost(usage, price_of(self.s.pricing, model))
        self.spent += usd
        self.ledger.append(
            [
                SpendEntry(
                    ts=self.clock(),
                    lesson="_doctor",
                    variant=alias,
                    kind="doctor",
                    mode="live",
                    usd=usd,
                    prompt_tokens=usage.prompt_tokens,
                    completion_tokens=usage.completion_tokens,
                    pricing_version=self.s.pricing.version,
                )
            ]
        )


def _worst_usd(s: Settings, alias: str, calls: int) -> float:
    price = price_of(s.pricing, s.models.aliases[alias].expected_upstream)
    return calls * (200 * price.input_per_mtok + PROBE_MAX_TOKENS * price.output_per_mtok) / 1e6


async def probe(
    s: Settings,
    gw: LiteLLMGateway,
    ledger: SpendLedger,
    r: DoctorReport,
    clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> None:
    """Paid probes, all in one OpenCode Go session: capabilities per chat role alias, then
    zero reasoning tokens on every alias declared `reasoning = "off"`."""
    spend = _ProbeSpend(s, ledger, clock)
    token = GATEWAY_SESSION.set(f"lab-doctor-{uuid.uuid4().hex[:12]}")
    try:
        if await _capability_probes(s, gw, spend, r):
            await _reasoning_probes(s, gw, spend, r)
    finally:
        GATEWAY_SESSION.reset(token)


async def _reasoning_probes(
    s: Settings, gw: LiteLLMGateway, spend: _ProbeSpend, r: DoctorReport
) -> None:
    for alias in sorted(s.models.reasoning_off()):
        name = f"reasoning {alias}"
        missing = _missing_key(s, alias)
        if missing:
            r.add(name, "skip", f"{missing} is empty in .env")
            continue
        refused = spend.refused(_worst_usd(s, alias, 1))
        if refused:
            r.add(name, "fail", f"refused: {refused}")
            return
        req = ChatRequest(
            role="doctor",
            alias=alias,
            messages=(Message(role="user", content="Reply with OK."),),
            max_tokens=PROBE_MAX_TOKENS,
            extra=merge_extras(alias, s.models, None),
        )
        try:
            res = await gw.complete(req)
        except (TransportError, GatewayRequestError) as exc:
            r.add(name, "warn", f"could not check: {exc}")
            continue
        expected = s.models.aliases[alias].expected_upstream
        spend.charge(alias, res.usage, res.upstream_model, expected)
        tokens = res.usage.reasoning_tokens
        served = "" if res.upstream_model == expected else f" (served by {res.upstream_model})"
        if tokens:
            r.add(
                name,
                "fail",
                f"{alias} reported {tokens} reasoning tokens{served} but models.toml declares"
                " reasoning off: fix the gateway deployment before measuring",
            )
        else:
            r.add(name, "ok", f"0 reasoning tokens{served}")


async def _capability_probes(
    s: Settings, gw: LiteLLMGateway, spend: _ProbeSpend, r: DoctorReport
) -> bool:
    """One tiny streamed request per chat alias plus seed / strict-schema probes on each.
    False when the budget guard refused (no further paid probes)."""
    chat_aliases = sorted(
        {a for role, a in s.models.roles.items() if role not in ("embedder", "reranker")}
    )
    for alias in chat_aliases:
        missing = _missing_key(s, alias)
        if missing:
            r.add(f"probe {alias}", "skip", f"{missing} is empty in .env")
            continue
        upstream = s.models.aliases[alias].expected_upstream
        refused = spend.refused(_worst_usd(s, alias, 3))
        if refused:
            r.add(f"probe {alias}", "fail", f"refused: {refused}")
            return False
        base = [Message(role="user", content='Reply with the JSON {"ok": true}.')]
        extra = merge_extras(alias, s.models, None)
        attempts: list[tuple[str, ChatRequest]] = [
            (
                "stream",
                ChatRequest(
                    role="doctor",
                    alias=alias,
                    messages=tuple(base),
                    max_tokens=PROBE_MAX_TOKENS,
                    extra=extra,
                ),
            ),
            (
                "seed",
                ChatRequest(
                    role="doctor",
                    alias=alias,
                    messages=tuple(base),
                    seed=1,
                    max_tokens=PROBE_MAX_TOKENS,
                    extra=extra,
                ),
            ),
            (
                "json_schema",
                ChatRequest(
                    role="doctor",
                    alias=alias,
                    messages=tuple(base),
                    max_tokens=PROBE_MAX_TOKENS,
                    extra=extra,
                    response_format={
                        "type": "json_schema",
                        "json_schema": {
                            "name": "ok",
                            "strict": True,
                            "schema": {
                                "type": "object",
                                "properties": {"ok": {"type": "boolean"}},
                                "required": ["ok"],
                                "additionalProperties": False,
                            },
                        },
                    },
                ),
            ),
        ]
        results: list[str] = []
        for label, req in attempts:
            try:
                res = await gw.complete(req)
            except (TransportError, GatewayRequestError) as exc:
                results.append(f"{label}: no ({exc})")
                continue
            spend.charge(alias, res.usage, res.upstream_model, upstream)
            served = "" if res.upstream_model == upstream else f", served by {res.upstream_model}"
            ttft = f"{res.ttft_ms:.0f} ms" if res.ttft_ms is not None else "n/a"
            results.append(f"{label}: yes (TTFT {ttft}{served})")
        failed = all(": no" in x for x in results)
        r.add(f"probe {alias}", "fail" if failed else "ok", "; ".join(results))
    return True


async def run_doctor(
    s: Settings,
    *,
    http: httpx.AsyncClient | None = None,
    with_probe: bool = False,
) -> DoctorReport:
    report = DoctorReport()
    _local(s, report)
    client = http or httpx.AsyncClient()
    try:
        gateway_ok = await _gateway(s, client, report)
        await _opencode_usage(s, client, report)
        await _langfuse(s, client, report)
        await _services(s, client, report)
        if with_probe:
            if not gateway_ok:
                report.add("probe", "skip", "gateway not healthy")
            else:
                gw = LiteLLMGateway(
                    base_url=s.env.litellm_base_url or "",
                    api_key=s.env.litellm_master_key or "",
                    clock=SystemClock(),
                    timeout_s=s.lab.timeout_s,
                    http_client=client,
                )
                await probe(s, gw, JsonlSpendLedger(s.paths.ledger), report)
    finally:
        if http is None:
            await client.aclose()
    return report
