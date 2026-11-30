"""Pure scene builders. Measured strings arrive in `SceneFacts` from narrative.py."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from lesson_contract import Badge, Entity, Group, Link, Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene, sequence
from lesson_contract.models import EntityKind, EntityStatus


@dataclass(frozen=True)
class SceneFacts:
    model: str
    brief: str
    wrong_write_badge: str  # e.g. "25% wrong"
    wrong_write_payload: str
    interventions_badge: str  # e.g. "0.42 rejected"
    approval_wrong_badge: str  # "0% wrong"
    handoff_badge: str  # "8% handed off"
    tight_handoff_badge: str
    give_up_summary: str
    rejected_payload: str


_CELLS: dict[str, tuple[EntityKind, str, int, int, str | None]] = {
    "customer": ("client", "Customer", 0, 1, "τ-bench retail brief"),
    "llm": ("llm", "LLM", 1, 0, None),
    "agent": ("agent", "Support agent", 2, 1, "LangGraph StateGraph"),
    "read_tools": ("tool", "Read tools", 4, 0, "7 lookups"),
    "write_tools": ("tool", "Write tools", 4, 2, "7 actions"),
    "store": ("database", "Retail store", 5, 1, "users · orders · products"),
    "ckpt": ("checkpointer", "Checkpoints", 2, 3, "Postgres · per step"),
    "gate": ("validator", "Approval gate", 3, 2, "interrupt()"),
    "reviewer": ("human", "Reviewer", 3, 3, "scripted customer"),
    "escalation": ("queue", "Human queue", 0, 3, "transfer_to_human_agents"),
}


def _e(
    id: str,
    status: EntityStatus = "idle",
    badges: Iterable[Badge] = (),
    sublabel: str | None = None,
    facts: SceneFacts | None = None,
) -> Entity:
    kind, label, col, row, default = _CELLS[id]
    if id == "llm" and facts is not None:
        default = facts.model
    return entity(
        id, kind, label, col, row, sublabel=sublabel or default, status=status, badges=list(badges)
    )


def _b(text: str, tone: str = "info") -> Badge:
    assert len(text) <= 24, f"badge too long ({len(text)}): {text!r}"
    return badge(text, tone)  # type: ignore[arg-type]


def _base_links(*, write_label: str = "write, unreviewed") -> list[Link]:
    return [
        link("customer", "agent", arrow="both"),
        link("agent", "llm", arrow="both"),
        link("agent", "read_tools", arrow="both", label="read"),
        link("agent", "write_tools", arrow="both", label=write_label),
        link("read_tools", "store", arrow="end"),
        link("write_tools", "store", arrow="end"),
    ]


def _gate_links() -> list[Link]:
    return [
        link("customer", "agent", arrow="both"),
        link("agent", "llm", arrow="both"),
        link("agent", "read_tools", arrow="both", label="read call", style="dashed"),
        link("agent", "gate", arrow="end", label="write call", style="dashed"),
        link("gate", "write_tools", arrow="end"),
        link("gate", "reviewer", arrow="both", label="interrupt / resume"),
        link("read_tools", "store", arrow="end"),
        link("write_tools", "store", arrow="end"),
        link("agent", "ckpt", arrow="both"),
    ]


def _graph_group(*members: str) -> Group:
    return group("graph", "LangGraph graph", *members)


def no_brakes(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e("agent", "active", facts=facts),
            _e("read_tools", "active", facts=facts),
            _e("write_tools", "warning", [_b(facts.wrong_write_badge, "bad")], facts=facts),
            _e("store", facts=facts),
        ],
        links=_base_links(),
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            flow("ask", "agent", "llm", order=1),
            flow("tool_call", "llm", "agent", kind="response", label="tool call", order=2),
            (
                flow("read", "agent", "read_tools", label="get_order_details", order=3),
                flow("read_store", "read_tools", "store", order=3),
            ),
            (
                flow("store_back", "store", "read_tools", kind="response", order=4),
                flow("read_back", "read_tools", "agent", kind="response", order=4),
            ),
            flow("ask2", "agent", "llm", order=5),
            flow("write_call", "llm", "agent", kind="response", label="write call", order=6),
            (
                flow(
                    "write",
                    "agent",
                    "write_tools",
                    label="exchange items",
                    payload=facts.wrong_write_payload,
                    order=7,
                ),
                flow("write_store", "write_tools", "store", order=7),
            ),
            flow("reply", "agent", "customer", kind="response", label="reply", order=8),
        ),
        groups=[_graph_group("agent", "read_tools", "write_tools")],
    )


def crash_mid_task(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e("agent", "error", [_b("crashed after write", "bad")], facts=facts),
            _e("read_tools", "active", facts=facts),
            _e("write_tools", "warning", [_b("already applied", "warning")], facts=facts),
            _e("store", "warning", facts=facts),
        ],
        links=_base_links(write_label="write"),
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            (
                flow("cancel", "agent", "write_tools", label="cancel_pending_order", order=1),
                flow("cancel_store", "write_tools", "store", order=1),
            ),
            flow("killed", "write_tools", "agent", kind="error", label="process killed", order=2),
            flow("rerun", "customer", "agent", label="rerun from scratch", order=3),
            (
                flow("reread", "agent", "read_tools", label="re-read everything", order=4),
                flow("reread_store", "read_tools", "store", order=4),
            ),
            flow(
                "stale",
                "agent",
                "write_tools",
                kind="error",
                label="order no longer pending",
                order=5,
            ),
            flow("reply", "agent", "customer", kind="response", label="reply", order=6),
        ),
        groups=[_graph_group("agent", "read_tools", "write_tools")],
    )


def checkpoint_resume(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e("agent", "active", [_b("resumed", "good")], facts=facts),
            _e("read_tools", "active", facts=facts),
            _e("write_tools", "idle", [_b("replay = no-op", "good")], facts=facts),
            _e("store", facts=facts),
            _e("ckpt", "active", [_b("saved after every step", "info")], facts=facts),
        ],
        links=[
            *_base_links(write_label="write"),
            link("agent", "ckpt", arrow="both", label="save / load"),
        ],
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            flow("save1", "agent", "ckpt", kind="event", label="checkpoint", order=1),
            (
                flow("cancel", "agent", "write_tools", label="cancel_pending_order", order=2),
                flow("cancel_store", "write_tools", "store", order=2),
            ),
            flow("killed", "write_tools", "agent", kind="error", label="process killed", order=3),
            flow("resume", "ckpt", "agent", kind="response", label="resume thread", order=4),
            flow("replay", "agent", "write_tools", label="same key, no effect", order=5),
            flow("save2", "agent", "ckpt", kind="event", label="checkpoint", order=6),
            flow("reply", "agent", "customer", kind="response", label="reply", order=7),
        ),
        groups=[_graph_group("agent", "read_tools", "write_tools")],
    )


def approve_writes(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e("agent", "active", facts=facts),
            _e("read_tools", "active", facts=facts),
            _e("gate", "active", [_b("pauses every write", "info")], facts=facts),
            _e("write_tools", "active", [_b(facts.approval_wrong_badge, "good")], facts=facts),
            _e("store", facts=facts),
            _e("ckpt", "idle", [_b("holds pending call", "info")], facts=facts),
            _e("reviewer", "active", [_b(facts.interventions_badge, "warning")], facts=facts),
        ],
        links=_gate_links(),
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            (
                flow("read", "agent", "read_tools", label="get_order_details", order=1),
                flow("read_store", "read_tools", "store", order=1),
            ),
            flow(
                "propose",
                "agent",
                "gate",
                label="exchange_delivered_order_items",
                payload=facts.rejected_payload,
                order=2,
            ),
            flow("interrupt1", "gate", "reviewer", kind="event", label="interrupt()", order=3),
            flow(
                "reject",
                "reviewer",
                "gate",
                kind="response",
                label="rejected: not what I asked",
                order=4,
            ),
            flow(
                "rej_back",
                "gate",
                "agent",
                kind="response",
                label="rejection as tool result",
                order=5,
            ),
            flow("retry", "agent", "gate", label="corrected exchange", order=6),
            flow("interrupt2", "gate", "reviewer", kind="event", label="interrupt()", order=7),
            flow("approve", "reviewer", "gate", kind="response", label="approved", order=8),
            (
                flow("write", "gate", "write_tools", label="write", order=9),
                flow("write_store", "write_tools", "store", order=9),
            ),
            flow("reply", "agent", "customer", kind="response", label="reply", order=10),
        ),
        groups=[_graph_group("agent", "read_tools", "gate", "write_tools")],
    )


def step_budget(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e(
                "agent",
                "active",
                [_b("≤ 12 turns", "info"), _b("3 errors → handoff", "info")],
                facts=facts,
            ),
            _e("read_tools", "active", facts=facts),
            _e("gate", "active", facts=facts),
            _e("write_tools", "active", facts=facts),
            _e("store", facts=facts),
            _e("ckpt", "idle", facts=facts),
            _e("reviewer", "idle", facts=facts),
            _e("escalation", "idle", [_b(facts.handoff_badge, "neutral")], facts=facts),
        ],
        links=[
            *_gate_links(),
            link("agent", "escalation", arrow="end", label="give_up", style="dashed"),
        ],
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            (
                flow("read", "agent", "read_tools", label="get_order_details", order=1),
                flow("read_store", "read_tools", "store", order=1),
            ),
            (
                flow(
                    "err",
                    "store",
                    "read_tools",
                    kind="response",
                    label="Error: order not found",
                    order=2,
                ),
                flow("err_back", "read_tools", "agent", kind="response", order=2),
            ),
            flow("retry", "agent", "read_tools", label="same call again", order=3),
            flow(
                "err2",
                "read_tools",
                "agent",
                kind="response",
                label="Error: order not found",
                order=4,
            ),
            flow(
                "handoff",
                "agent",
                "escalation",
                kind="event",
                label="handoff + summary",
                payload=facts.give_up_summary,
                order=5,
            ),
        ),
        groups=[_graph_group("agent", "read_tools", "gate", "write_tools")],
    )


def tight_budget(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e(
                "agent",
                "active",
                [_b("≤ 6 turns", "warning"), _b("3 errors → handoff", "info")],
                facts=facts,
            ),
            _e("read_tools", "active", facts=facts),
            _e("gate", "active", facts=facts),
            _e("write_tools", "active", facts=facts),
            _e("store", facts=facts),
            _e("ckpt", "idle", facts=facts),
            _e("reviewer", "idle", facts=facts),
            _e("escalation", "active", [_b(facts.tight_handoff_badge, "warning")], facts=facts),
        ],
        links=[
            *_gate_links(),
            link("agent", "escalation", arrow="end", label="give_up", style="dashed"),
        ],
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            (
                flow("auth", "agent", "read_tools", label="find_user_id_by_name_zip", order=1),
                flow("auth_store", "read_tools", "store", order=1),
            ),
            (
                flow("order", "agent", "read_tools", label="get_order_details", order=2),
                flow("order_store", "read_tools", "store", order=2),
            ),
            (
                flow("product", "agent", "read_tools", label="get_product_details", order=3),
                flow("product_store", "read_tools", "store", order=3),
            ),
            flow(
                "handoff",
                "agent",
                "escalation",
                kind="event",
                label="budget hit at 6 turns",
                order=4,
            ),
        ),
        groups=[_graph_group("agent", "read_tools", "gate", "write_tools")],
    )


def recap(facts: SceneFacts) -> Scene:
    return scene(
        entities=[
            _e("customer", facts=facts),
            _e("llm", "active", facts=facts),
            _e("agent", "active", [_b("≤ 12 turns", "info")], facts=facts),
            _e("read_tools", "active", facts=facts),
            _e("gate", "active", facts=facts),
            _e("write_tools", "active", facts=facts),
            _e("store", facts=facts),
            _e("ckpt", "active", facts=facts),
            _e("reviewer", "idle", facts=facts),
            _e("escalation", "idle", facts=facts),
        ],
        links=[
            *_gate_links(),
            link("agent", "escalation", arrow="end", label="give_up", style="dashed"),
        ],
        flows=sequence(
            flow("brief", "customer", "agent", label="brief", payload=facts.brief),
            flow("save", "agent", "ckpt", kind="event", label="checkpoint", order=1),
            (
                flow("read", "agent", "read_tools", label="read", order=2),
                flow("read_store", "read_tools", "store", order=2),
            ),
            flow("write_call", "agent", "gate", label="write call", order=3),
            flow("interrupt", "gate", "reviewer", kind="event", label="interrupt()", order=4),
            flow("approve", "reviewer", "gate", kind="response", label="approved", order=5),
            (
                flow("write", "gate", "write_tools", label="write", order=6),
                flow("write_store", "write_tools", "store", order=6),
            ),
            flow("reply", "agent", "customer", kind="response", label="reply", order=7),
        ),
        groups=[_graph_group("agent", "read_tools", "gate", "write_tools")],
    )


def assert_badge_lengths(facts: SceneFacts) -> None:
    for text in (
        facts.wrong_write_badge,
        facts.interventions_badge,
        facts.approval_wrong_badge,
        facts.handoff_badge,
        facts.tight_handoff_badge,
    ):
        if len(text) > 24:
            raise AssertionError(f"badge exceeds 24 chars: {text!r}")
