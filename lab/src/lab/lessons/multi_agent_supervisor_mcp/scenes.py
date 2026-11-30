"""Animated scenes for each step (7 cols x 4 rows)."""

from __future__ import annotations

from lesson_contract import Scene
from lesson_contract.authoring import badge, entity, flow, group, link, scene

from lab import authoring as la
from lab.domain.types import LessonResults
from lab.lessons.multi_agent_supervisor_mcp.prose import clip_badge, fmt_misroute

DOMAINS = ("restaurant", "hotel", "attraction", "train")


def _user(**kw):
    return entity("user", "client", "Traveller", 0, 0, sublabel="MultiWOZ goal", **kw)


def _agent(**kw):
    return entity("agent", "agent", "Travel agent", 3, 0, sublabel="10 tools · ReAct", **kw)


def _supervisor(**kw):
    return entity("supervisor", "agent", "Supervisor", 3, 0, sublabel="4 handoff tools", **kw)


def _router(**kw):
    return entity("router", "service", "Triage", 1, 0, sublabel="1 call · JSON schema", **kw)


def _tools(active: set[str]):
    specs = (
        ("t_restaurant", 0, "Restaurant tools", "find · get · book"),
        ("t_hotel", 2, "Hotel tools", "find · get · book"),
        ("t_attraction", 4, "Attraction tools", "find · get"),
        ("t_train", 6, "Train tools", "find · book"),
    )
    return [
        entity(
            eid,
            "tool",
            label,
            col,
            2,
            sublabel=sub,
            status="active" if eid in active else "idle",
        )
        for eid, col, label, sub in specs
    ]


def _mcps(row: int, active: set[str]):
    specs = (
        ("mcp_restaurant", 0, "Restaurant MCP", "stdio · 3 tools"),
        ("mcp_hotel", 2, "Hotel MCP", "stdio · 3 tools"),
        ("mcp_attraction", 4, "Attraction MCP", "stdio · 2 tools"),
        ("mcp_train", 6, "Train MCP", "stdio · 2 tools"),
    )
    return [
        entity(
            eid,
            "mcp_server",
            label,
            col,
            row,
            sublabel=sub,
            status="active" if eid in active else "idle",
        )
        for eid, col, label, sub in specs
    ]


def _workers(active: set[str]):
    specs = (
        ("w_restaurant", 0, "Restaurant worker", "3 tools · ≤ 6 turns"),
        ("w_hotel", 2, "Hotel worker", "3 tools · ≤ 6 turns"),
        ("w_attraction", 4, "Attraction worker", "2 tools · ≤ 6 turns"),
        ("w_train", 6, "Train worker", "2 tools · ≤ 6 turns"),
    )
    return [
        entity(
            eid,
            "agent",
            label,
            col,
            2,
            sublabel=sub,
            status="active" if eid in active else "idle",
        )
        for eid, col, label, sub in specs
    ]


def _team_groups():
    return [group(f"team_{d}", f"{d.capitalize()} team", f"w_{d}", f"mcp_{d}") for d in DOMAINS]


def _mcp_group():
    return group("mcp", "MCP servers · stdio", *[f"mcp_{d}" for d in DOMAINS])


def _preview(results: LessonResults, variant: str, *, stratum: str | None = None) -> str:
    def where(r):
        return stratum is None or r.stratum == stratum

    try:
        record = la.example(results, variant, where)
    except LookupError:
        return "Cambridge travel goal"
    reply = ""
    if record.output and isinstance(record.output, dict):
        reply = str(record.output.get("reply") or "")
    return la.truncate_payload(reply or f"goal {record.sample_id}")


def one_agent(results: LessonResults) -> Scene:
    payload = _preview(results, "single_inproc", stratum="two_domain")
    return scene(
        entities=[
            _user(status="idle"),
            _agent(status="active", badges=[badge("10 tools in one prompt")]),
            *_tools({"t_restaurant", "t_train"}),
        ],
        links=[
            link("user", "agent", arrow="both"),
            link("agent", "t_restaurant", arrow="both"),
            link("agent", "t_hotel", arrow="both"),
            link("agent", "t_attraction", arrow="both"),
            link("agent", "t_train", arrow="both"),
        ],
        flows=[
            flow("goal", "user", "agent", kind="request", order=0, payload=payload),
            flow("find_restaurants", "agent", "t_restaurant", kind="request", order=1),
            flow("rows", "t_restaurant", "agent", kind="response", order=2),
            flow("book_restaurant", "agent", "t_restaurant", kind="request", order=3),
            flow("ref", "t_restaurant", "agent", kind="response", order=4, label="ref"),
            flow("find_trains", "agent", "t_train", kind="request", order=5),
            flow("trains", "t_train", "agent", kind="response", order=6),
            flow("book_train", "agent", "t_train", kind="request", order=7),
            flow("tref", "t_train", "agent", kind="response", order=8, label="ref"),
            flow("reply", "agent", "user", kind="response", order=9, label="bookings + details"),
        ],
    )


def mcp_servers(results: LessonResults) -> Scene:
    tool_p50 = la.fmt_metric(results, "single_mcp", "tool_ms_p50")
    payload = _preview(results, "single_mcp", stratum="two_domain")
    return scene(
        entities=[
            _user(status="idle"),
            _agent(
                status="active",
                badges=[badge(clip_badge(f"tool p50 {tool_p50}"), "info")],
            ),
            *_mcps(2, {"mcp_restaurant", "mcp_train"}),
        ],
        links=[
            link("user", "agent", arrow="both"),
            link("agent", "mcp_restaurant", arrow="both", label="JSON-RPC · stdio"),
            link("agent", "mcp_hotel", arrow="both"),
            link("agent", "mcp_attraction", arrow="both"),
            link("agent", "mcp_train", arrow="both"),
        ],
        flows=[
            flow("goal", "user", "agent", kind="request", order=0, payload=payload),
            flow(
                "find",
                "agent",
                "mcp_restaurant",
                kind="request",
                order=1,
                label="call_tool find_restaurants",
            ),
            flow("rows", "mcp_restaurant", "agent", kind="response", order=2),
            flow("book", "agent", "mcp_restaurant", kind="request", order=3),
            flow("ref", "mcp_restaurant", "agent", kind="response", order=4, label="ref"),
            flow("find_t", "agent", "mcp_train", kind="request", order=5),
            flow("trains", "mcp_train", "agent", kind="response", order=6),
            flow("book_t", "agent", "mcp_train", kind="request", order=7),
            flow("tref", "mcp_train", "agent", kind="response", order=8, label="ref"),
            flow("reply", "agent", "user", kind="response", order=9, label="bookings + details"),
        ],
        groups=[_mcp_group()],
    )


def supervisor_scene(results: LessonResults) -> Scene:
    handoffs = la.fmt_metric(results, "supervisor", "handoffs_per_task")
    return scene(
        entities=[
            _user(status="idle"),
            _supervisor(
                status="active",
                badges=[badge(clip_badge(f"{handoffs} / task"), "warning")],
            ),
            *_workers({"w_restaurant", "w_train"}),
            *_mcps(3, {"mcp_restaurant", "mcp_train"}),
        ],
        links=[
            link("user", "supervisor", arrow="both"),
            link("supervisor", "w_restaurant", arrow="both", label="handoff"),
            link("supervisor", "w_hotel", arrow="both"),
            link("supervisor", "w_attraction", arrow="both"),
            link("supervisor", "w_train", arrow="both"),
            *[link(f"w_{d}", f"mcp_{d}", arrow="both") for d in DOMAINS],
        ],
        flows=[
            flow("goal", "user", "supervisor", kind="request", order=0),
            flow(
                "ask_r",
                "supervisor",
                "w_restaurant",
                kind="request",
                order=1,
                label="ask_restaurant_worker",
            ),
            flow(
                "find_r",
                "w_restaurant",
                "mcp_restaurant",
                kind="request",
                order=2,
                label="find + book",
            ),
            flow(
                "ref_r",
                "mcp_restaurant",
                "w_restaurant",
                kind="response",
                order=3,
                label="ref",
            ),
            flow(
                "report_r",
                "w_restaurant",
                "supervisor",
                kind="response",
                order=4,
                label="report",
            ),
            flow(
                "ask_t",
                "supervisor",
                "w_train",
                kind="request",
                order=5,
                label="ask_train_worker",
            ),
            flow("find_t", "w_train", "mcp_train", kind="request", order=6, label="find + book"),
            flow("ref_t", "mcp_train", "w_train", kind="response", order=7, label="ref"),
            flow("report_t", "w_train", "supervisor", kind="response", order=8, label="report"),
            flow("reply", "supervisor", "user", kind="response", order=9, label="combined reply"),
        ],
        groups=_team_groups(),
    )


def simple_single(results: LessonResults) -> Scene:
    payload = _preview(results, "single_mcp_one", stratum="one_domain")
    return scene(
        entities=[
            _user(status="idle"),
            _agent(status="active", badges=[badge("1 domain")]),
            *_mcps(2, {"mcp_hotel"}),
        ],
        links=[
            link("user", "agent", arrow="both"),
            *[link("agent", f"mcp_{d}", arrow="both") for d in DOMAINS],
        ],
        flows=[
            flow("goal", "user", "agent", kind="request", order=0, payload=payload),
            flow("find", "agent", "mcp_hotel", kind="request", order=1, label="find_hotels"),
            flow("rows", "mcp_hotel", "agent", kind="response", order=2),
            flow("book", "agent", "mcp_hotel", kind="request", order=3, label="book_hotel"),
            flow("ref", "mcp_hotel", "agent", kind="response", order=4, label="ref"),
            flow("reply", "agent", "user", kind="response", order=5, label="booking + details"),
        ],
        groups=[_mcp_group()],
    )


def simple_supervisor(results: LessonResults) -> Scene:
    return scene(
        entities=[
            _user(status="idle"),
            _supervisor(
                status="active",
                badges=[badge(clip_badge("1 worker, 2 extra turns"), "warning")],
            ),
            *_workers({"w_hotel"}),
            *_mcps(3, {"mcp_hotel"}),
        ],
        links=[
            link("user", "supervisor", arrow="both"),
            link("supervisor", "w_restaurant", arrow="both"),
            link("supervisor", "w_hotel", arrow="both", label="handoff"),
            link("supervisor", "w_attraction", arrow="both"),
            link("supervisor", "w_train", arrow="both"),
            *[link(f"w_{d}", f"mcp_{d}", arrow="both") for d in DOMAINS],
        ],
        flows=[
            flow("goal", "user", "supervisor", kind="request", order=0),
            flow(
                "ask",
                "supervisor",
                "w_hotel",
                kind="request",
                order=1,
                label="ask_hotel_worker",
            ),
            flow("find", "w_hotel", "mcp_hotel", kind="request", order=2, label="find + book"),
            flow("ref", "mcp_hotel", "w_hotel", kind="response", order=3, label="ref"),
            flow("report", "w_hotel", "supervisor", kind="response", order=4, label="report"),
            flow(
                "reply",
                "supervisor",
                "user",
                kind="response",
                order=5,
                label="reply (restated)",
            ),
        ],
        groups=_team_groups(),
    )


def triage_router(results: LessonResults, *, recap: bool = False) -> Scene:
    misroute = fmt_misroute(results, "routed")
    cost = la.fmt_metric(results, "routed", "cost_per_1k_usd")
    router_badge = (
        badge(clip_badge(f"{cost} / 1k tasks"), "good")
        if recap
        else badge(clip_badge(f"{misroute} misrouted"))
    )
    return scene(
        entities=[
            _user(status="idle"),
            _router(status="active", badges=[router_badge]),
            _supervisor(status="active" if recap else "idle"),
            *_workers(set() if recap else {"w_hotel"}),
            *_mcps(3, set() if recap else {"mcp_hotel"}),
        ],
        links=[
            link("user", "router", arrow="both"),
            link("router", "supervisor", arrow="both", label="2+ domains"),
            link("router", "w_restaurant", arrow="both", style="dashed"),
            link("router", "w_hotel", arrow="both", style="dashed", label="1 domain: direct"),
            link("router", "w_attraction", arrow="both", style="dashed"),
            link("router", "w_train", arrow="both", style="dashed"),
            *[link("supervisor", f"w_{d}", arrow="both") for d in DOMAINS],
            *[link(f"w_{d}", f"mcp_{d}", arrow="both") for d in DOMAINS],
        ],
        flows=(
            [
                flow("goal", "user", "router", kind="request", order=0),
                flow("direct", "router", "w_hotel", kind="request", order=1, label="1 domain"),
                flow("reply", "w_hotel", "router", "user", kind="response", order=2, label="reply"),
                flow("goal2", "user", "router", kind="request", order=3),
                flow("multi", "router", "supervisor", kind="request", order=4, label="2+ domains"),
                flow(
                    "reply2",
                    "supervisor",
                    "router",
                    "user",
                    kind="response",
                    order=5,
                    label="reply",
                ),
            ]
            if recap
            else [
                flow("hgoal", "user", "router", kind="request", order=0, label="hotel goal"),
                flow(
                    "direct",
                    "router",
                    "w_hotel",
                    kind="request",
                    order=1,
                    label="1 domain: direct",
                ),
                flow("find", "w_hotel", "mcp_hotel", kind="request", order=2, label="find + book"),
                flow("ref", "mcp_hotel", "w_hotel", kind="response", order=3, label="ref"),
                flow("reply", "w_hotel", "router", "user", kind="response", order=4, label="reply"),
                flow(
                    "rtgoal",
                    "user",
                    "router",
                    kind="request",
                    order=5,
                    label="restaurant + train goal",
                ),
                flow("multi", "router", "supervisor", kind="request", order=6, label="2 domains"),
                flow(
                    "ask_r",
                    "supervisor",
                    "w_restaurant",
                    kind="request",
                    order=7,
                    label="handoff",
                ),
                flow(
                    "report_r",
                    "w_restaurant",
                    "supervisor",
                    kind="response",
                    order=8,
                    label="report",
                ),
                flow("ask_t", "supervisor", "w_train", kind="request", order=9, label="handoff"),
                flow(
                    "report_t",
                    "w_train",
                    "supervisor",
                    kind="response",
                    order=10,
                    label="report",
                ),
                flow(
                    "combined",
                    "supervisor",
                    "router",
                    "user",
                    kind="response",
                    order=11,
                    label="combined reply",
                ),
            ]
        ),
        groups=_team_groups(),
    )
