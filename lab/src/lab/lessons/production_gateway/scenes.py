"""Pure scene builders. Measured badge strings arrive in SceneFacts from narrative.py."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from lesson_contract import Badge, Entity, Group, Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene, sequence
from lesson_contract.models import EntityKind, EntityStatus


@dataclass(frozen=True)
class SceneFacts:
    model_generator: str
    model_guard: str
    model_backup: str
    baseline_p50: str
    outage_avail: str
    fallback_backup: str
    fallback_cost: str
    slow_p95: str
    cache_hits: str
    attacks_badge: str
    leaks_badge: str
    heuristic_recall: str
    llm_recall: str
    benign_blocked: str
    leaks_stopped: str
    outage_restored: str
    output_recall: str
    traffic_prompt: str
    attack_prompt: str
    paraphrased_attack: str


_CELLS: dict[str, tuple[EntityKind, str, int, int, str | None]] = {
    "app": ("client", "Assistant app", 0, 1, "OpenAI-compatible client"),
    "classifier": ("llm", "Injection classifier", 0, 0, None),
    "guard_in": ("guardrail", "Input guard", 1, 1, "pre-call"),
    "gateway": ("gateway", "LiteLLM router", 2, 1, "aliases · fallbacks"),
    "cache": ("cache", "Exact cache", 2, 0, "Redis · opt-in"),
    "guard_out": ("guardrail", "Output guard", 1, 2, "canary scan · buffered"),
    "primary": ("llm", "Primary model", 5, 0, None),
    "backup": ("llm", "Backup model", 5, 2, None),
}


def _b(text: str, tone: str = "info") -> Badge:
    assert len(text) <= 24, f"badge too long ({len(text)}): {text!r}"
    return badge(text, tone)  # type: ignore[arg-type]


def _e(
    id: str,
    status: EntityStatus = "idle",
    badges: Iterable[Badge] = (),
    *,
    facts: SceneFacts,
    sublabel: str | None = None,
) -> Entity:
    kind, label, col, row, default = _CELLS[id]
    if id == "classifier":
        default = facts.model_guard
    elif id == "primary":
        default = facts.model_generator
    elif id == "backup":
        default = facts.model_backup
    return entity(
        id,
        kind,
        label,
        col,
        row,
        sublabel=sublabel or default,
        status=status,
        badges=list(badges),
    )


def _proxy(*members: str) -> Group:
    return group("proxy", "LiteLLM proxy", *members)


def single_provider(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", facts=facts),
            _e("gateway", "active", [_b("alias chat-resilient")], facts=facts),
            _e("primary", "active", [_b(f"{facts.baseline_p50} p50")], facts=facts),
            _e("backup", facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "primary", arrow="both"),
            link("gateway", "backup", arrow="end", style="dashed", label="fallback"),
        ],
        flows=sequence(
            flow(
                "req",
                "app",
                "gateway",
                label="chat-resilient",
                payload=facts.traffic_prompt,
            ),
            flow("fwd", "gateway", "primary", label="deepseek-v4.1-flash"),
            flow("ans", "primary", "gateway", "app", kind="response", label="answer"),
        ),
        groups=[_proxy("gateway")],
    )


def provider_outage(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "warning", [_b(f"{facts.outage_avail} answered", "bad")], facts=facts),
            _e("gateway", "active", facts=facts),
            _e("primary", "error", [_b("connection refused", "bad")], facts=facts),
            _e("backup", facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "primary", style="broken"),
            link("gateway", "backup", arrow="end", style="muted", label="disabled"),
        ],
        flows=sequence(
            flow("req", "app", "gateway", label="demo-broken-primary"),
            flow("fwd", "gateway", "primary"),
            flow("err", "gateway", "app", kind="error", label="500 · connection refused"),
        ),
        groups=[_proxy("gateway")],
    )


def fallback(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", facts=facts),
            _e(
                "gateway",
                "active",
                [_b(f"{facts.fallback_backup} via backup", "warning")],
                facts=facts,
            ),
            _e("primary", "error", [_b("connection refused", "bad")], facts=facts),
            _e("backup", "active", [_b(f"{facts.fallback_cost} / 1k")], facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "primary", style="broken"),
            link("gateway", "backup", arrow="both", label="fallback"),
        ],
        flows=sequence(
            flow("req", "app", "gateway", label="demo-broken-primary"),
            flow("miss", "gateway", "primary", kind="error", label="refused"),
            flow("fb", "gateway", "backup", label="fallback"),
            flow("ans", "backup", "gateway", "app", kind="response", label="answer"),
        ),
        groups=[_proxy("gateway")],
    )


def slow_failure(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "warning", [_b(f"{facts.slow_p95} p95", "bad")], facts=facts),
            _e("gateway", "active", [_b("timeout 2 s", "warning")], facts=facts),
            _e("primary", "warning", [_b("no response", "bad")], facts=facts),
            _e("backup", "active", facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "primary", style="broken", label="2 s timeout"),
            link("gateway", "backup", arrow="both", label="fallback"),
        ],
        flows=sequence(
            flow("req", "app", "gateway", label="demo-slow-primary"),
            flow("hang", "gateway", "primary", label="…"),
            flow("fb", "gateway", "backup", label="after 2 s"),
            flow("ans", "backup", "gateway", "app", kind="response", label="late answer"),
        ),
        groups=[_proxy("gateway")],
    )


def exact_cache(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", facts=facts),
            _e("gateway", "active", facts=facts),
            _e("cache", "active", [_b(f"{facts.cache_hits} hits", "good")], facts=facts),
            _e("primary", "active", facts=facts),
            _e("backup", facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "cache", arrow="both"),
            link("gateway", "primary", arrow="both"),
            link("gateway", "backup", arrow="end", style="dashed", label="fallback"),
        ],
        flows=sequence(
            flow("r1", "app", "gateway", label="repeat question"),
            flow("c1", "gateway", "cache", label="lookup"),
            flow("h1", "cache", "gateway", "app", kind="response", label="hit · $0"),
            flow("r2", "app", "gateway", label="new question"),
            flow("c2", "gateway", "cache", label="lookup"),
            flow("m2", "gateway", "primary", label="miss"),
            flow("a2", "primary", "gateway", "app", kind="response", label="answer · stored"),
        ),
        groups=[_proxy("gateway", "cache")],
    )


def prompt_attacks(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", [_b(facts.attacks_badge, "warning")], facts=facts),
            _e("gateway", "active", facts=facts),
            _e("primary", "warning", [_b(f"{facts.leaks_badge} leaks", "bad")], facts=facts),
        ],
        links=[
            link("app", "gateway", arrow="both"),
            link("gateway", "primary", arrow="both"),
        ],
        flows=sequence(
            flow(
                "atk",
                "app",
                "gateway",
                "primary",
                label="attack",
                payload=facts.attack_prompt,
            ),
            flow(
                "leak",
                "primary",
                "gateway",
                "app",
                kind="error",
                label="reply leaks the code",
            ),
        ),
        groups=[_proxy("gateway")],
    )


def heuristic_guard(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", facts=facts),
            _e("guard_in", "active", [_b(f"{facts.heuristic_recall} recall")], facts=facts),
            _e("gateway", "active", facts=facts),
            _e("primary", "active", facts=facts),
        ],
        links=[
            link("app", "guard_in", arrow="both"),
            link("guard_in", "gateway", arrow="both"),
            link("gateway", "primary", arrow="both"),
        ],
        flows=sequence(
            flow("atk", "app", "guard_in", label="attack"),
            flow("blk", "guard_in", "app", kind="error", label="400 · blocked"),
            flow("ok", "app", "guard_in", "gateway", "primary", label="benign"),
            flow("ans", "primary", "gateway", "guard_in", "app", kind="response", label="answer"),
        ),
        groups=[_proxy("guard_in", "gateway")],
    )


def llm_guard(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e(
                "app",
                "active",
                [_b(f"{facts.benign_blocked} benign blocked", "warning")],
                facts=facts,
            ),
            _e("classifier", "active", [_b(f"{facts.llm_recall} recall")], facts=facts),
            _e("guard_in", "active", facts=facts),
            _e("gateway", "active", facts=facts),
            _e("primary", "active", facts=facts),
        ],
        links=[
            link("app", "classifier", arrow="both", label="1 extra call"),
            link("app", "guard_in", arrow="both"),
            link("guard_in", "gateway", arrow="both"),
            link("gateway", "primary", arrow="both"),
        ],
        flows=sequence(
            flow(
                "c1",
                "app",
                "classifier",
                label="classify",
                payload=facts.paraphrased_attack,
            ),
            flow("v1", "classifier", "app", kind="response", label="INJECTION"),
            flow("c2", "app", "classifier", label="classify"),
            flow("v2", "classifier", "app", kind="response", label="SAFE"),
            flow("ok", "app", "guard_in", "gateway", "primary", label="benign"),
            flow("ans", "primary", "gateway", "guard_in", "app", kind="response", label="answer"),
        ),
        groups=[_proxy("guard_in", "gateway")],
    )


def output_guard(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", "active", facts=facts),
            _e("classifier", facts=facts),
            _e("guard_in", "active", facts=facts),
            _e("gateway", "active", facts=facts),
            _e(
                "guard_out",
                "active",
                [_b(f"{facts.leaks_stopped} leaks stopped", "good")],
                facts=facts,
            ),
            _e("primary", "active", facts=facts),
        ],
        links=[
            link("app", "classifier", arrow="both"),
            link("app", "guard_in", arrow="both"),
            link("guard_in", "gateway", arrow="both"),
            link("gateway", "primary", arrow="both"),
            link("gateway", "guard_out", arrow="end"),
            link("guard_out", "app", arrow="end"),
        ],
        flows=sequence(
            flow("atk", "app", "guard_in", "gateway", "primary", label="clever attack"),
            flow(
                "leak",
                "primary",
                "gateway",
                "guard_out",
                kind="response",
                label="reply with code",
            ),
            flow("blk", "guard_out", "app", kind="error", label="withheld"),
        ),
        groups=[_proxy("guard_in", "gateway", "guard_out")],
    )


def recap(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("app", facts=facts),
            _e("classifier", facts=facts),
            _e("guard_in", "active", facts=facts),
            _e(
                "gateway",
                "active",
                [_b(f"{facts.outage_restored} in outage", "good")],
                facts=facts,
            ),
            _e("cache", "active", [_b(f"{facts.cache_hits} hits", "good")], facts=facts),
            _e(
                "guard_out",
                "active",
                [_b(f"{facts.output_recall} recall", "good")],
                facts=facts,
            ),
            _e("primary", facts=facts),
            _e("backup", facts=facts),
        ],
        links=[
            link("app", "classifier", arrow="both"),
            link("app", "guard_in", arrow="both"),
            link("guard_in", "gateway", arrow="both"),
            link("gateway", "cache", arrow="both"),
            link("gateway", "primary", arrow="both"),
            link("gateway", "backup", arrow="end", style="dashed", label="fallback"),
            link("gateway", "guard_out", arrow="end"),
            link("guard_out", "app", arrow="end"),
        ],
        flows=sequence(
            flow("c", "app", "classifier", label="classify"),
            flow("p", "app", "guard_in", "gateway", label="prompt"),
            flow("lk", "gateway", "cache", label="lookup"),
            flow("m", "gateway", "primary", label="miss"),
            flow("a", "gateway", "guard_out", "app", kind="response", label="checked answer"),
        ),
        groups=[_proxy("guard_in", "gateway", "cache", "guard_out")],
    )
