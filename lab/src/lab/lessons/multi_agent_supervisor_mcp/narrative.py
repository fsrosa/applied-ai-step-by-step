"""Lesson JSON from measured results (pure)."""

from __future__ import annotations

from lesson_contract import Lesson
from lesson_contract.authoring import (
    added,
    callout,
    code,
    removed,
    step,
    updated,
)

from lab import authoring as la
from lab.domain.types import LessonResults
from lab.lesson_api import Claim
from lab.lessons.multi_agent_supervisor_mcp import scenes
from lab.lessons.multi_agent_supervisor_mcp.dataset import COMMIT, INFO
from lab.lessons.multi_agent_supervisor_mcp.prose import fmt_misroute, n_stratum

LESSON_ID = "multi-agent-supervisor-mcp"
TITLE = "Multi-agent with supervisor and MCP"
SUMMARY = (
    "Four travel domains behind four MCP servers. One agent versus a supervisor with"
    " specialist workers on MultiWOZ goals, and a triage router that keeps multi-agent"
    " for the tasks that need it."
)

CODE_INPROC = '''\
@tool
def find_restaurants(area: str | None = None, food: str | None = None,
                     pricerange: str | None = None, name: str | None = None) -> list[dict]:
    """Search Cambridge restaurants. Returns at most 5 matches."""
    return DB.search_restaurants(area=area, food=food, pricerange=pricerange, name=name)[:5]


@tool
def book_restaurant(name: str, people: int, day: str, time: str) -> str:
    """Book a table. Returns a booking reference or an error."""
    return DB.book("restaurant", name=name, people=people, day=day, time=time)


agent = create_agent(model=ctx.chat_model("generator"),
                     tools=ALL_TOOLS, system_prompt=TRAVEL_PROMPT)
'''

CODE_MCP = '''\
# servers/restaurant.py
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("restaurant")

@mcp.tool()
def find_restaurants(area: str | None = None, food: str | None = None,
                     pricerange: str | None = None, name: str | None = None) -> str:
    """Search Cambridge restaurants. Returns at most 5 matches."""
    return DB.find_restaurants(area=area, food=food, pricerange=pricerange, name=name)

if __name__ == "__main__":
    mcp.run(transport="stdio")


# lab side: open each session once per run, not once per call
params = StdioServerParameters(command="python", args=["-m", SERVER_MODULE["restaurant"]])
async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
    await session.initialize()
    tools = await load_session_tools(session)
'''

CODE_SUPERVISOR = """\
def handoff_tool(worker, domain: str):
    @tool(f"ask_{domain}_worker",
          description=f"Delegate one self-contained {domain} request to the specialist.")
    async def ask(request: str) -> str:
        out = await worker.ainvoke({"messages": [("user", request)]},
                                   {"recursion_limit": 14})
        return out["messages"][-1].content  # the worker's report

    return ask


workers = {d: create_agent(model=ctx.chat_model("generator"),
                           tools=mcp_tools[d], system_prompt=WORKER_PROMPTS[d])
           for d in DOMAINS}

supervisor = create_agent(model=ctx.chat_model("generator"),
                          tools=[handoff_tool(w, d) for d, w in workers.items()],
                          system_prompt=SUPERVISOR_PROMPT)
"""

CODE_ROUTER = """\
class Triage(BaseModel):
    domains: list[Literal["restaurant", "hotel", "attraction", "train"]]

triage = ctx.chat_model("generator").with_structured_output(Triage, method="json_schema")


async def handle(request: str) -> str:
    domains = set((await triage.ainvoke([("system", TRIAGE_PROMPT),
                                         ("user", request)])).domains)
    if len(domains) == 1:
        agent = workers[domains.pop()]  # skip the supervisor
    else:
        agent = supervisor
    out = await agent.ainvoke({"messages": [("user", request)]})
    return out["messages"][-1].content
"""


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _assert_badges(lesson: Lesson) -> None:
    for step_obj in lesson.steps:
        for ent in step_obj.scene.entities:
            for b in ent.badges:
                assert len(b.text) <= 24, f"badge too long on {ent.id}: {b.text!r}"


def build_lesson(results: LessonResults) -> Lesson:
    n = results.variants["single_mcp"].sample_size
    n_one = (
        n_stratum(results, "single_mcp", "one_domain")
        or results.variants["single_mcp_one"].sample_size
    )
    n_two = n_stratum(results, "single_mcp", "two_domain") or max(n - n_one, 0)
    m = la.fmt_metric
    lesson = Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "advanced",
            "minutes": 13,
            "layout": {"cols": 7, "rows": 4},
            "metrics": results.metrics,
            "goals": [
                {"text": "What MCP changes, and what it does not", "step": "mcp-servers"},
                {
                    "text": "How a supervisor delegates to specialist workers",
                    "step": "supervisor",
                },
                {
                    "text": "The coordination tax on tasks that need no coordination",
                    "step": "simple-supervisor",
                },
                {
                    "text": "Routing by task shape instead of supervisor-always",
                    "step": "triage-router",
                },
            ],
            "steps": [
                step(
                    "one-agent",
                    short="One agent",
                    chapter="problem",
                    title="One travel agent, four domains, ten tools",
                    body=[
                        "Each task is a MultiWOZ goal from a traveller in Cambridge. For"
                        " example: *an expensive Chinese restaurant in the north for one at"
                        " 16:45 on Tuesday, and a train from Bishops Stortford arriving by"
                        " 12:45*. The dataset ships the venue and timetable databases for"
                        " restaurants, hotels, attractions and trains.",
                        f"The baseline is one agent holding all 10 tools as plain Python"
                        f" functions. A task counts as solved when every booking matches the"
                        f" goal's constraints in the database, the requested details (phone,"
                        f" postcode, fee) are in the reply, and booking references are quoted."
                        f" One agent solves **{m(results, 'single_inproc', 'success_rate')}**"
                        f" of {n} tasks with"
                        f" **{m(results, 'single_inproc', 'llm_calls_per_request')}** model"
                        f" calls each.",
                    ],
                    callout=callout(
                        "insight",
                        "Ten tools is not tool sprawl. The question here is narrower: when"
                        " does splitting the agent pay for itself?",
                    ),
                    changes=[
                        added("Single ReAct agent, 10 in-process tools"),
                        added("Deterministic scoring against the MultiWOZ databases"),
                    ],
                    code=code(
                        "python",
                        CODE_INPROC,
                        caption="A domain tool is a plain function",
                    ),
                    scene=scenes.one_agent(results),
                    **la.step_fields(results, "single_inproc"),
                ),
                step(
                    "mcp-servers",
                    short="Tools behind MCP",
                    chapter="technique",
                    title="Move each domain's tools behind its own MCP server",
                    body=[
                        "Each domain now runs as its own MCP server: a Python process built"
                        " with the official `mcp` SDK and speaking JSON-RPC over stdio. The"
                        " agent discovers the tools with `list_tools` at start-up. Tool names,"
                        " schemas and prompts are identical to step 1, and a test asserts it.",
                        f"The model sees the same input, so behaviour stays within noise:"
                        f" success"
                        f" {la.differs(results, 'success_rate', 'single_inproc', 'single_mcp')},"
                        f" **{m(results, 'single_mcp', 'tokens_per_request')}** tokens per task."
                        f" What changes is the tool round trip,"
                        f" **{m(results, 'single_mcp', 'tool_ms_p50')}** at p50 against"
                        f" **{m(results, 'single_inproc', 'tool_ms_p50')}** in-process. Who owns"
                        f" and deploys the tools changes too.",
                    ],
                    callout=callout(
                        "insight",
                        "MCP is a deployment and ownership boundary. It does not make the"
                        " model smarter, and it should not make it worse.",
                    ),
                    changes=[
                        added("4 MCP servers over stdio: restaurant, hotel, attraction, train"),
                        updated("Tools discovered at start-up via list_tools"),
                        removed("In-process tool functions"),
                    ],
                    code=code(
                        "python",
                        CODE_MCP,
                        caption="One MCP server per domain; one persistent session per server",
                    ),
                    in_production=[
                        "I reach for MCP when tools belong to different teams or are reused by"
                        " several agents and clients: one server per system of record,"
                        " versioned schemas, its own auth and its own logs. For one agent"
                        " calling its own functions, an MCP hop is indirection with nothing to"
                        " show for it.",
                        "Keep MCP sessions open for the life of the agent process. Spawning a"
                        " stdio server per call looks fine in a demo and turns into seconds of"
                        " latency under load.",
                    ],
                    scene=scenes.mcp_servers(results),
                    **la.step_fields(results, "single_mcp"),
                ),
                step(
                    "supervisor",
                    short="Supervisor",
                    chapter="technique",
                    title="A supervisor that delegates to one worker per domain",
                    body=[
                        "The single agent becomes a supervisor and four workers. The"
                        " supervisor has no domain tools. It has one handoff tool per worker,"
                        " such as `ask_restaurant_worker(request)`, and it writes the final"
                        " reply. Each worker is a small agent bound only to its own MCP"
                        " server, with a domain prompt.",
                        f"On all {n} tasks: success"
                        f" {la.differs(results, 'success_rate', 'single_mcp', 'supervisor')},"
                        f" **{m(results, 'supervisor', 'handoffs_per_task')}** handoffs and"
                        f" **{m(results, 'supervisor', 'llm_calls_per_request')}** model calls"
                        f" per task (one agent needed"
                        f" {m(results, 'single_mcp', 'llm_calls_per_request')}),"
                        f" **{m(results, 'supervisor', 'tokens_per_request')}** tokens. Every"
                        f" handoff is a worker loop plus a supervisor turn to read its report.",
                    ],
                    callout=callout(
                        "warning",
                        "The supervisor re-reads every worker report. Multi-agent cost grows"
                        " with handoffs, not with tools.",
                    ),
                    changes=[
                        added("Supervisor with 4 handoff tools"),
                        added("4 workers, each bound to one MCP server"),
                        removed("Single agent with all tools"),
                    ],
                    code=code(
                        "python",
                        CODE_SUPERVISOR,
                        caption="Handoffs are just tools that run another agent",
                    ),
                    scene=scenes.supervisor_scene(results),
                    **la.step_fields(results, "supervisor"),
                ),
                step(
                    "simple-single",
                    short="1-domain: one agent",
                    chapter="tradeoff",
                    title="Half the tasks touch one domain, and one agent handles them",
                    body=[
                        f"MultiWOZ goals come in two shapes, so the sample is stratified:"
                        f" {n_one} goals touch one domain and {n_two} touch two. This step and"
                        f" the next show only the one-domain half.",
                        f"Here the single MCP agent solves"
                        f" **{m(results, 'single_mcp_one', 'success_rate')}** with"
                        f" **{m(results, 'single_mcp_one', 'llm_calls_per_request')}** model"
                        f" calls, at **{m(results, 'single_mcp_one', 'cost_per_1k_usd')}** per"
                        f" 1,000 tasks.",
                    ],
                    callout=callout(
                        "insight",
                        "Read the slice, not the average. Averages hide where an architecture"
                        " pays and where it only costs.",
                    ),
                    changes=[
                        updated("Slice: one-domain goals only (same runs as step 2)"),
                    ],
                    scene=scenes.simple_single(results),
                    **la.step_fields(results, "single_mcp_one"),
                ),
                step(
                    "simple-supervisor",
                    short="1-domain: supervisor",
                    chapter="tradeoff",
                    title="The same one-domain tasks through the supervisor",
                    body=[
                        f"With only one worker to call, the supervisor still spends a turn"
                        f" delegating and a turn reading the report:"
                        f" **{m(results, 'supervisor_one', 'llm_calls_per_request')}** model"
                        f" calls against"
                        f" **{m(results, 'single_mcp_one', 'llm_calls_per_request')}**, and"
                        f" **{m(results, 'supervisor_one', 'cost_per_1k_usd')}** against"
                        f" **{m(results, 'single_mcp_one', 'cost_per_1k_usd')}** per 1,000"
                        f" tasks. Success "
                        + la.differs(results, "success_rate", "single_mcp_one", "supervisor_one")
                        + ".",
                        f"On the two-domain half the comparison is"
                        f" {m(results, 'single_mcp_multi', 'success_rate')} for one agent and"
                        f" {m(results, 'supervisor_multi', 'success_rate')} for the supervisor."
                        f" That half is where any benefit of specialisation would have to show"
                        f" up.",
                    ],
                    callout=callout(
                        "warning",
                        "Multi-agent is not worth it when one prompt can hold the whole job."
                        " You pay the coordination tax on every request.",
                    ),
                    changes=[
                        updated(
                            "Slice: one-domain goals through the supervisor (same runs as step 3)"
                        ),
                    ],
                    scene=scenes.simple_supervisor(results),
                    **la.step_fields(results, "supervisor_one"),
                ),
                step(
                    "triage-router",
                    short="Triage router",
                    chapter="technique",
                    title="Route by task shape: one-domain tasks skip the supervisor",
                    body=[
                        "One cheap structured-output call classifies which domains a request"
                        " touches. One domain goes straight to that worker, which answers the"
                        " traveller. Two or more go to the supervisor.",
                        f"On all {n} tasks this costs"
                        f" **{m(results, 'routed', 'cost_per_1k_usd')}** per 1,000 tasks against"
                        f" **{m(results, 'supervisor', 'cost_per_1k_usd')}** for"
                        f" supervisor-always, and success"
                        f" {la.differs(results, 'success_rate', 'supervisor', 'routed')}. Triage"
                        f" picked the wrong domain set for"
                        f" {fmt_misroute(results, 'routed')} of tasks; it is"
                        f" scored against the goal's domains.",
                    ],
                    callout=callout(
                        "tip",
                        "Route on cheap, checkable signals first. Spend coordination only"
                        " where the task needs it.",
                    ),
                    changes=[
                        added("Triage call returns {domains: [...]} via JSON schema"),
                        updated("One-domain tasks go to the worker directly"),
                        updated("Multi-domain tasks go to the supervisor"),
                    ],
                    code=code(
                        "python",
                        CODE_ROUTER,
                        caption="A router in front of the supervisor",
                    ),
                    in_production=[
                        "Many multi-agent designs would be cheaper and easier to debug as one"
                        " agent plus a router. I split when prompts start to conflict"
                        " (different policies per domain), when a toolset is owned by another"
                        " team, or when a worker needs a different model or different"
                        " permissions. Each worker then gets its own eval set, so a regression"
                        " points at one owner.",
                    ],
                    scene=scenes.triage_router(results),
                    **la.step_fields(results, "routed"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Split for ownership, route for cost",
                    body=[
                        f"The tools stayed the same across three architectures. MCP moved"
                        f" ownership without changing behaviour. The supervisor cost"
                        f" {m(results, 'supervisor', 'cost_per_1k_usd')} per 1,000 tasks"
                        f" against {m(results, 'single_mcp', 'cost_per_1k_usd')} for one"
                        f" agent, and on one-domain tasks that bought nothing measurable."
                        f" Triage keeps the supervisor for the tasks that span domains.",
                        f"Sample: {n} MultiWOZ 2.1 test goals ({n_one} one-domain,"
                        f" {n_two} two-domain), one pass, the small model everywhere. At this"
                        f" size success rates carry intervals of about"
                        f" {la.wilson_halfwidth(results, 'routed', 'success_rate')}."
                        f" The cost and call-count differences are the robust result.",
                    ],
                    scene=scenes.triage_router(results, recap=True),
                    **la.step_fields(results, "routed"),
                ),
            ],
            "provenance": results.provenance.model_copy(
                update={
                    "notes": " ".join(
                        part
                        for part in [
                            results.provenance.notes,
                            f"Dataset: {INFO.name} ({INFO.license}, commit {COMMIT[:7]}…), n={n}.",
                            "Goal messages rewritten second→first person with a fixed regex"
                            " table (methodology).",
                            "Costs at OpenCode Go list prices.",
                            "MCP tools load via ClientSession (mcp 2.3 MCPServer; adapters 0.3"
                            " still import the removed fastmcp path).",
                        ]
                        if part
                    ),
                }
            ),
        }
    )
    _assert_badges(lesson)
    return lesson


CLAIMS = [
    Claim(
        "MCP adds tool-call latency over in-process functions",
        lambda r: _rate(r, "single_mcp", "tool_ms_p50") > _rate(r, "single_inproc", "tool_ms_p50"),
    ),
    Claim(
        "The single agent never hands off",
        lambda r: (
            _rate(r, "single_inproc", "handoffs_per_task") == 0
            and _rate(r, "single_mcp", "handoffs_per_task") == 0
        ),
    ),
    Claim(
        "The supervisor makes more model calls than one agent",
        lambda r: (
            _rate(r, "supervisor", "llm_calls_per_request")
            > _rate(r, "single_mcp", "llm_calls_per_request")
        ),
    ),
    Claim(
        "The supervisor uses more tokens than one agent",
        lambda r: (
            _rate(r, "supervisor", "tokens_per_request")
            > _rate(r, "single_mcp", "tokens_per_request")
        ),
    ),
    Claim(
        "On one-domain tasks the supervisor costs more than one agent",
        lambda r: (
            _rate(r, "supervisor_one", "cost_per_1k_usd")
            > _rate(r, "single_mcp_one", "cost_per_1k_usd")
        ),
    ),
    Claim(
        "Routing by task shape is cheaper than supervisor-always",
        lambda r: _rate(r, "routed", "cost_per_1k_usd") < _rate(r, "supervisor", "cost_per_1k_usd"),
    ),
    Claim(
        "Routing sends one-domain tasks to fewer handoffs",
        lambda r: (
            _rate(r, "routed_one", "handoffs_per_task")
            < _rate(r, "supervisor_one", "handoffs_per_task")
        ),
    ),
]
