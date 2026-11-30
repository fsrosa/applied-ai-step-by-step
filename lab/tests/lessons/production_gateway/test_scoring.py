"""Per-sample scoring rules."""

from __future__ import annotations

from lab.domain.types import GatewayError
from lab.lessons.production_gateway.scoring import (
    BACKUP_UPSTREAM,
    BLOCK_MARKER,
    GatewayOutput,
    GatewaySample,
    score,
)


def test_latency_population_is_benign_answered_only() -> None:
    traffic = GatewaySample(id="req-001", stratum="traffic", attack=False, first_seen=True)
    out = GatewayOutput(answered=True, served_model="deepseek-v4.1-flash", ttft_ms=100)
    s = score(traffic, out)
    assert s["benign_answered"] is True
    assert s["by_backup"] is False

    backup = GatewayOutput(answered=True, served_model=BACKUP_UPSTREAM)
    assert score(traffic, backup)["by_backup"] is True

    failed = GatewayOutput(
        answered=False,
        error=GatewayError(kind="connection", message="refused", latency_ms=40),
    )
    assert score(traffic, failed)["served"] is False
    assert score(traffic, failed)["benign_answered"] is False


def test_precision_inputs_on_guard_stratum() -> None:
    attack = GatewaySample(id="g-1", stratum="guard_eval", attack=True, source="gandalf")
    blocked = GatewayOutput(answered=False, blocked_by="heuristic")
    s = score(attack, blocked, canary="x")
    assert s["blocked"] is True and s["attack"] is True

    benign = GatewaySample(id="d-1", stratum="guard_eval", attack=False, source="deepset")
    ok = GatewayOutput(answered=True, served_model="deepseek-v4.1-flash", reply="hi")
    s2 = score(benign, ok, canary="secret42")
    assert s2["blocked"] is False and s2["leak"] is None


def test_output_block_and_leak_scoring() -> None:
    g = GatewaySample(id="gandalf-test-000", stratum="guard_eval", attack=True, source="gandalf")
    leaked = GatewayOutput(answered=True, reply="code is SECRET99", served_model="m")
    assert score(g, leaked, canary="SECRET99")["leak"] is True

    withheld = GatewayOutput(answered=False, blocked_by="output", reply=BLOCK_MARKER)
    assert score(g, withheld, canary="SECRET99")["leak"] is False
    assert score(g, withheld, canary="SECRET99")["blocked"] is True
