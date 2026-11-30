from __future__ import annotations

import datetime as dt
import json
import shutil
from pathlib import Path
from typing import Any

import httpx
import respx

from lab.adapters.opencode_usage import USAGE_URL
from lab.adapters.settings import LAB_DIR, REPO_ROOT, Env, Paths, Settings, load_settings
from lab.adapters.spend_ledger import JsonlSpendLedger
from lab.doctor import run_doctor
from lab.domain.types import SpendEntry

BASE = "http://gateway.test"


def _settings(tmp_path: Path, **env: Any) -> Settings:
    lab = tmp_path / "lab"
    shutil.copytree(LAB_DIR / "config", lab / "config")
    values: dict[str, Any] = {
        "litellm_base_url": BASE,
        "litellm_master_key": "sk-test",
        "opencode_api_key": "",
        "langfuse_public_key": None,
        "langfuse_secret_key": None,
        "pgvector_url": None,
    } | env
    return load_settings(Paths(repo=REPO_ROOT, lab=lab), Env(_env_file=None, **values))


def _model_info(s: Settings, **wrong: str) -> dict[str, Any]:
    return {
        "data": [
            {
                "model_name": alias,
                "litellm_params": {"model": "openai/" + wrong.get(alias, cfg.expected_upstream)},
                "model_info": {},
            }
            for alias, cfg in s.models.aliases.items()
        ]
    }


def _by_name(report: Any) -> dict[str, Any]:
    return {c.name: c for c in report.checks}


@respx.mock
async def test_unreachable_gateway_fails_and_says_what_still_works(tmp_path: Path) -> None:
    respx.get(f"{BASE}/health/liveliness").mock(side_effect=httpx.ConnectError("refused"))
    report = await run_doctor(_settings(tmp_path), http=httpx.AsyncClient())
    checks = _by_name(report)
    assert checks["gateway"].status == "fail"
    assert "--fake" in checks["gateway"].detail
    assert checks["provider key"].status == "warn"
    assert checks["openrouter key"].status == "skip"
    assert "chat-alt" in checks["openrouter key"].detail
    assert checks["langfuse"].status == "warn"
    assert report.exit_code == 3


@respx.mock
async def test_alias_served_by_another_model_fails(tmp_path: Path) -> None:
    s = _settings(tmp_path)
    respx.get(f"{BASE}/health/liveliness").mock(return_value=httpx.Response(200, json="ok"))
    respx.get(f"{BASE}/model/info").mock(
        return_value=httpx.Response(200, json=_model_info(s, judge="deepseek-v4.1-flash"))
    )
    checks = _by_name(await run_doctor(s, http=httpx.AsyncClient()))
    assert checks["aliases"].status == "fail"
    assert "judge -> deepseek-v4.1-flash" in checks["aliases"].detail


def _sse(reasoning: int = 0) -> bytes:
    usage: dict[str, Any] = {"prompt_tokens": 20, "completion_tokens": 3 + reasoning}
    if reasoning:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    chunks = [
        {
            "model": "x",
            "choices": [{"index": 0, "delta": {"content": "{}"}, "finish_reason": "stop"}],
        },
        {"model": "x", "choices": [], "usage": usage},
    ]
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def _usage(percent: float = 12, status: str = "ok") -> respx.Route:
    return respx.get(USAGE_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "usage": {
                    "rolling": {
                        "status": status,
                        "percent": percent,
                        "resetsAt": "2026-11-30T20:23:49.000Z",
                    },
                    "weekly": {"status": "ok", "percent": 3, "resetsAt": "2026-12-07T00:00:00Z"},
                }
            },
        )
    )


@respx.mock
async def test_probe_records_doctor_spend(tmp_path: Path) -> None:
    s = _settings(tmp_path, opencode_api_key="oc-test", openrouter_api_key="or-test")
    respx.get(f"{BASE}/health/liveliness").mock(return_value=httpx.Response(200, json="ok"))
    respx.get(f"{BASE}/model/info").mock(return_value=httpx.Response(200, json=_model_info(s)))
    _usage()
    chat = respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, content=_sse(), headers={"content-type": "text/event-stream"}
        )
    )
    report = await run_doctor(s, http=httpx.AsyncClient(), with_probe=True)
    probes = [c for c in report.checks if c.name.startswith(("probe ", "reasoning "))]
    assert probes and all(c.status == "ok" for c in probes)
    entries = JsonlSpendLedger(s.paths.ledger).entries()
    assert entries and {e.kind for e in entries} == {"doctor"}
    sessions = {c.request.headers["x-opencode-session"] for c in chat.calls}
    assert len(sessions) == 1 and next(iter(sessions)).startswith("lab-doctor-")


@respx.mock
async def test_doctor_fails_when_a_reasoning_off_alias_reports_reasoning_tokens(
    tmp_path: Path,
) -> None:
    s = _settings(tmp_path, opencode_api_key="oc-test", openrouter_api_key="or-test")
    respx.get(f"{BASE}/health/liveliness").mock(return_value=httpx.Response(200, json="ok"))
    respx.get(f"{BASE}/model/info").mock(return_value=httpx.Response(200, json=_model_info(s)))
    _usage()
    respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, content=_sse(reasoning=37), headers={"content-type": "text/event-stream"}
        )
    )
    report = await run_doctor(s, http=httpx.AsyncClient(), with_probe=True)
    check = _by_name(report)["reasoning chat-small"]
    assert check.status == "fail"
    assert "37 reasoning tokens" in check.detail and "chat-small" in check.detail
    assert report.exit_code == 3


@respx.mock
async def test_doctor_usage_check_is_skipped_without_a_key(tmp_path: Path) -> None:
    respx.get(f"{BASE}/health/liveliness").mock(side_effect=httpx.ConnectError("refused"))
    usage = _usage()
    checks = _by_name(await run_doctor(_settings(tmp_path), http=httpx.AsyncClient()))
    assert checks["opencode.usage"].status == "skip"
    assert not usage.called


@respx.mock
async def test_doctor_shows_the_remaining_go_allowance(tmp_path: Path) -> None:
    respx.get(f"{BASE}/health/liveliness").mock(side_effect=httpx.ConnectError("refused"))
    usage = _usage(percent=12)
    s = _settings(tmp_path, opencode_api_key="oc-test")
    check = _by_name(await run_doctor(s, http=httpx.AsyncClient()))["opencode.usage"]
    assert check.status == "ok" and "rolling 12%" in check.detail and "weekly 3%" in check.detail
    sent = usage.calls.last.request
    assert sent.headers["user-agent"].startswith("applied-ai-lab/")
    assert sent.headers["authorization"] == "Bearer oc-test"


@respx.mock
async def test_doctor_fails_when_the_go_allowance_is_rate_limited(tmp_path: Path) -> None:
    respx.get(f"{BASE}/health/liveliness").mock(side_effect=httpx.ConnectError("refused"))
    _usage(percent=100, status="rate-limited")
    s = _settings(tmp_path, opencode_api_key="oc-test")
    check = _by_name(await run_doctor(s, http=httpx.AsyncClient()))["opencode.usage"]
    assert check.status == "fail" and "rolling window resets" in check.detail


@respx.mock
async def test_probe_skips_openrouter_aliases_without_their_key(tmp_path: Path) -> None:
    s = _settings(tmp_path, opencode_api_key="oc-test")
    _usage()
    respx.get(f"{BASE}/health/liveliness").mock(return_value=httpx.Response(200, json="ok"))
    respx.get(f"{BASE}/model/info").mock(return_value=httpx.Response(200, json=_model_info(s)))
    chat = respx.post(f"{BASE}/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, content=_sse(), headers={"content-type": "text/event-stream"}
        )
    )
    report = await run_doctor(s, http=httpx.AsyncClient(), with_probe=True)
    checks = _by_name(report)
    assert checks["probe chat-alt"].status == "skip"
    assert "OPENROUTER_API_KEY" in checks["probe chat-alt"].detail
    assert checks["probe chat-small"].status == "ok"
    probed = {json.loads(c.request.content)["model"] for c in chat.calls}
    assert "chat-alt" not in probed and "chat-small" in probed
    assert report.exit_code == 0


@respx.mock
async def test_probe_is_refused_near_the_total_cap(tmp_path: Path) -> None:
    s = _settings(tmp_path, opencode_api_key="oc-test", openrouter_api_key="or-test")
    JsonlSpendLedger(s.paths.ledger).append(
        [
            SpendEntry(
                ts=dt.datetime(2026, 11, 30, tzinfo=dt.UTC),
                lesson="x",
                kind="run",
                mode="live",
                usd=s.lab.total_max_usd,
                prompt_tokens=0,
                completion_tokens=0,
                pricing_version="v",
            )
        ]
    )
    respx.get(f"{BASE}/health/liveliness").mock(return_value=httpx.Response(200, json="ok"))
    respx.get(f"{BASE}/model/info").mock(return_value=httpx.Response(200, json=_model_info(s)))
    _usage()
    chat = respx.post(f"{BASE}/v1/chat/completions")
    report = await run_doctor(s, http=httpx.AsyncClient(), with_probe=True)
    probes = [c for c in report.checks if c.name.startswith("probe ")]
    assert probes[0].status == "fail" and "total cap" in probes[0].detail
    assert not chat.called
