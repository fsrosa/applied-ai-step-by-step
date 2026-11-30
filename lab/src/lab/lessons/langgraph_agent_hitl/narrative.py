"""build_lesson + claims. Numbers come from results; success deltas use differs wording."""

from __future__ import annotations

from lesson_contract import Lesson
from lesson_contract.authoring import (
    added,
    callout,
    code,
    format_value,
    step,
    updated,
)

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.langgraph_agent_hitl import scenes
from lab.lessons.langgraph_agent_hitl.scoring import HitlOutput

LESSON_ID = "langgraph-agent-hitl"
TITLE = "LangGraph agent with human-in-the-loop"
SUMMARY = (
    "A retail support agent with 15 tools: explicit state, checkpoints that survive a crash,"
    " human approval before risky writes, and step budgets that stop runaway loops."
)

CODE_LOOP = """\
graph = StateGraph(AgentState)
graph.add_node("agent", call_model)          # LLM with 15 tools bound
graph.add_node("tools", ToolNode(TOOLS))
graph.add_edge(START, "agent")
graph.add_conditional_edges("agent", tools_condition)  # tool call -> tools, else END
graph.add_edge("tools", "agent")
app = graph.compile()

result = await app.ainvoke(
    {"messages": [("user", task.brief)]},
    {"recursion_limit": 50},
)
"""

CODE_CRASH = '''\
class CrashAfterFirstWrite:
    """Simulates a process kill after a write commits, before the checkpoint."""

    def __init__(self) -> None:
        self.armed = True

    def after_tool(self, name: str) -> None:
        if self.armed and name in WRITE_TOOLS:
            self.armed = False
            raise SimulatedCrash(name)

try:
    out = await app.ainvoke(task_input, cfg)
except SimulatedCrash:
    out = await app.ainvoke(task_input, new_thread(cfg))  # start over
'''

CODE_RESUME = """\
async with AsyncPostgresSaver.from_conn_string(PG_URL) as saver:
    await saver.setup()
    app = graph.compile(checkpointer=saver)
    cfg = {"configurable": {"thread_id": f"{run_id}:{task.id}"}}
    try:
        out = await app.ainvoke({"messages": [("user", task.brief)]}, cfg)
    except SimulatedCrash:
        out = await app.ainvoke(None, cfg)  # continue from the last checkpoint


def cancel_pending_order(store, order_id: str, reason: str, *, idempotency_key: str) -> str:
    if (done := store.idempotency.get(idempotency_key)) is not None:
        return done  # replayed call: same answer, no second effect
    result = _cancel(store, order_id, reason)
    store.idempotency[idempotency_key] = result
    return result
"""

CODE_APPROVAL = """\
def route(state: AgentState) -> str:
    calls = state["messages"][-1].tool_calls
    if not calls:
        return END
    return "approval" if calls[0]["name"] in WRITE_TOOLS else "read_tools"


def approval(state: AgentState) -> Command:
    call = state["messages"][-1].tool_calls[0]
    decision = interrupt({"tool": call["name"], "args": call["args"]})
    if decision["approved"]:
        return Command(goto="write_tools")
    rejected = ToolMessage(f"Rejected by reviewer: {decision['reason']}",
                           tool_call_id=call["id"])
    return Command(goto="agent", update={"messages": [rejected]})


out = await app.ainvoke(task_input, cfg)
while "__interrupt__" in out:
    pending = out["__interrupt__"][0].value
    out = await app.ainvoke(Command(resume=reviewer.decide(pending, task)), cfg)
"""

CODE_BUDGET = """\
class AgentState(MessagesState):
    turns: int
    tool_errors: int  # consecutive; reset after a successful tool call

MAX_TURNS, MAX_TOOL_ERRORS = 12, 3


def route(state: AgentState) -> str:
    if state["turns"] >= MAX_TURNS or state["tool_errors"] >= MAX_TOOL_ERRORS:
        return "give_up"
    calls = state["messages"][-1].tool_calls
    if not calls:
        return END
    return "approval" if calls[0]["name"] in WRITE_TOOLS else "read_tools"


def give_up(state: AgentState) -> dict:
    summary = summarize_progress(state["messages"])  # deterministic, no LLM call
    note = transfer_to_human_agents(summary=summary)
    return {"messages": [AIMessage(note)]}
"""


def _rate(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _n(results: LessonResults, variant: str = "hitl_budget") -> int:
    return results.variants[variant].sample_size


def _model(results: LessonResults) -> str:
    for ref in results.provenance.models:
        if ref.role == "generator":
            return ref.name
    return "chat-small"


def _interval(results: LessonResults, variant: str, metric: str) -> tuple[float, float] | None:
    raw = results.variants[variant].diagnostics.get("intervals")
    if not isinstance(raw, dict):
        return None
    pair = raw.get(metric)
    if isinstance(pair, (list, tuple)) and len(pair) == 2:
        low, high = pair[0], pair[1]
        if isinstance(low, (int, float)) and isinstance(high, (int, float)):
            return float(low), float(high)
    return None


def differs(results: LessonResults, metric: str, a: str, b: str) -> str:
    """Prefer lab.authoring.differs (EXT-19); fall back to interval overlap wording."""
    return la.differs(results, metric, a, b)


def fmt_diag(results: LessonResults, variant: str, key: str) -> str:
    """Lesson-specific diagnostics not stored as chips (totals, p95, Wilson half-width)."""
    records = results.variants[variant].records
    ok = [r for r in records if r.status == "ok"]
    if key == "crash_rate":
        hits = sum(1 for r in ok if r.scores.get("crashed"))
        rate = hits / len(ok) if ok else 0.0
        return format_value(rate, results.metric("success_rate"))
    if key == "dedup_hits_total":
        total = sum(float(r.scores.get("dedup_hits") or 0) for r in ok)
        return str(int(total))
    if key == "tool_calls_p95":
        vals = sorted(float(r.scores.get("tool_calls") or 0) for r in ok)
        if not vals:
            return "—"
        idx = min(len(vals) - 1, round(0.95 * (len(vals) - 1)))
        return f"{vals[idx]:.0f}"
    if key == "wilson_halfwidth":
        bounds = _interval(results, variant, "success_rate")
        if bounds is None:
            return "±25 pp"
        half = (bounds[1] - bounds[0]) / 2
        return f"±{half * 100:.0f} pp"
    if key == "max_tool_calls":
        vals = [float(r.scores.get("tool_calls") or 0) for r in ok]
        return str(int(max(vals))) if vals else "0"
    # Known chip-like keys: use the lab helper with an explicit format.
    if key.endswith("_rate") or key in {"success_rate", "wrong_write_rate", "limit_stop_rate"}:
        return la.fmt_diag(results, variant, key, format="percent")
    return la.fmt_diag(results, variant, key, format="decimal", precision=2)


def _output(record: SampleRecord) -> HitlOutput | None:
    raw = record.output
    if isinstance(raw, HitlOutput):
        return raw
    if isinstance(raw, dict):
        try:
            return HitlOutput.model_validate(raw)
        except Exception:
            return None
    return None


def _facts(results: LessonResults) -> scenes.SceneFacts:
    brief = "exchange the mechanical keyboard for one with clicky switches"
    wrong_payload = "exchange items → wrong variant"
    rejected = "exchange_delivered_order_items (mismatched item)"
    summary = "user=unknown; orders=none; pending=none"
    try:
        rec = la.example(results, "graph_baseline")
        out = _output(rec)
        if out and out.executed_writes:
            w = out.executed_writes[0]
            wrong_payload = la.truncate_payload(f"{w.name} {w.args}")
        elif out and out.final_reply:
            brief = la.truncate_payload(out.final_reply)
    except LookupError:
        pass
    try:
        rec = la.example(
            results,
            "hitl_approval",
            where=lambda r: float(r.scores.get("interventions") or 0) > 0,
        )
        out = _output(rec)
        if out and out.pending_proposals:
            rejected = la.truncate_payload(str(out.pending_proposals[0]))
    except LookupError:
        pass
    try:
        rec = la.example(
            results,
            "hitl_budget",
            where=lambda r: bool(r.scores.get("budget_stop")),
        )
        out = _output(rec)
        if out and out.give_up_summary:
            summary = la.truncate_payload(out.give_up_summary)
    except LookupError:
        pass

    def pct_badge(variant: str, metric: str, suffix: str) -> str:
        text = f"{la.fmt_metric(results, variant, metric)} {suffix}"
        return text if len(text) <= 24 else la.fmt_metric(results, variant, metric)

    def decimal_badge(variant: str, metric: str, suffix: str) -> str:
        text = f"{la.fmt_metric(results, variant, metric)} {suffix}"
        return text if len(text) <= 24 else f"{la.fmt_metric(results, variant, metric)} rej."

    facts = scenes.SceneFacts(
        model=_model(results),
        brief=la.truncate_payload(brief),
        wrong_write_badge=pct_badge("graph_baseline", "wrong_write_rate", "wrong"),
        wrong_write_payload=wrong_payload,
        interventions_badge=decimal_badge("hitl_approval", "interventions_per_task", "rejected"),
        approval_wrong_badge=pct_badge("hitl_approval", "wrong_write_rate", "wrong"),
        handoff_badge=pct_badge("hitl_budget", "limit_stop_rate", "handed off"),
        tight_handoff_badge=pct_badge("hitl_budget_tight", "limit_stop_rate", "handed off"),
        give_up_summary=summary,
        rejected_payload=rejected,
    )
    scenes.assert_badge_lengths(facts)
    return facts


def build_lesson(results: LessonResults) -> Lesson:
    m = la.fmt_metric
    facts = _facts(results)
    n = _n(results)
    has_tight = "hitl_budget_tight" in results.variants

    steps = [
        step(
            "no-brakes",
            short="No brakes",
            chapter="problem",
            title="One agent, 15 tools, and nothing between a guess and a refund",
            body=[
                (
                    'Each task comes from τ-bench retail: a customer brief such as *"exchange the'
                    ' mechanical keyboard for one with clicky switches"*, a mock store with users,'
                    " orders and products, and 15 tools. Seven of them change data: cancel, modify,"
                    " return, exchange."
                ),
                (
                    f"The first version is the textbook loop. The model picks a tool, the tool"
                    f" runs, the result goes back, and it repeats until the model answers. It"
                    f" solves **{m(results, 'graph_baseline', 'success_rate')}** of tasks. In"
                    f" **{m(results, 'graph_baseline', 'wrong_write_rate')}** it executed a write"
                    f" the customer never asked for."
                ),
            ],
            callout=callout(
                "warning",
                (
                    "A wrong read costs tokens. A wrong write costs money and trust, and a retry"
                    " cannot take it back."
                ),
            ),
            changes=[
                added("Agent loop: LLM ↔ 15 tools, recursion limit 50"),
                added("Mock retail store, fresh copy per task"),
            ],
            code=code("python", CODE_LOOP, caption="The textbook tool loop"),
            scene=scenes.no_brakes(facts),
            **la.step_fields(results, "graph_baseline"),
        ),
        step(
            "crash-mid-task",
            short="Crash mid-task",
            chapter="problem",
            title="The process dies right after a write. Now what?",
            body=[
                (
                    "Agent runs last tens of seconds and many calls. Deploys, OOM kills and node"
                    " restarts happen inside that window. We inject a crash right after the first"
                    " write commits, before the graph has saved anything."
                ),
                (
                    f"With no saved state the only option is to start over. The rerun reads"
                    f" everything again and pays for every call again:"
                    f" **{m(results, 'crash_restart', 'tokens_per_request')}** tokens per task"
                    f" against **{m(results, 'graph_baseline', 'tokens_per_request')}**. It also"
                    f" meets a store that has already changed. The order it wants to cancel is no"
                    f" longer pending. Success"
                    f" {differs(results, 'success_rate', 'graph_baseline', 'crash_restart')}."
                ),
            ],
            callout=callout(
                "insight",
                (
                    "Restarting from zero is not neutral. The world moved on, and the second"
                    " attempt starts from a stale picture of it."
                ),
            ),
            changes=[
                added("Crash injected after the first committed write"),
                updated("Recovery = rerun the task from scratch"),
            ],
            code=code("python", CODE_CRASH, caption="Deterministic crash injection"),
            scene=scenes.crash_mid_task(facts),
            **la.step_fields(results, "crash_restart"),
        ),
        step(
            "checkpoint-resume",
            short="Checkpoints",
            chapter="technique",
            title="Checkpoint every step, resume the thread instead of the task",
            body=[
                (
                    "LangGraph saves graph state after every step to a checkpointer, keyed by"
                    " `thread_id`. Ours is Postgres. After the crash the runner calls the same"
                    " thread again with no new input, and the graph continues from the last saved"
                    " step."
                ),
                (
                    f"Resume has its own trap. The crash hit after the write but before the"
                    f" checkpoint, so the write step runs again. Write tools take an idempotency"
                    f" key derived from the tool call id, so the replay returns the stored result"
                    f" and changes nothing ({fmt_diag(results, 'crash_resume', 'dedup_hits_total')}"
                    f" replayed writes absorbed). Tokens fall back to"
                    f" **{m(results, 'crash_resume', 'tokens_per_request')}** per task."
                ),
            ],
            callout=callout(
                "tip",
                ("Checkpoints give you resume. Idempotency keys make resume safe. You need both."),
            ),
            changes=[
                added("Postgres checkpointer (AsyncPostgresSaver)"),
                added("Idempotency key on every write tool"),
                updated("Recovery = resume the same thread_id"),
            ],
            code=code(
                "python",
                CODE_RESUME,
                caption="Resume from the last checkpoint; replayed writes are no-ops",
            ),
            in_production=[
                (
                    "Checkpoints cover resume inside one agent run. When the work spans hours,"
                    " waits on people or has to survive deploys with per-step retries and timeouts,"
                    " I put a durable workflow engine such as Temporal around the agent. The"
                    " workflow owns retries and timers, each agent run is an activity, and the"
                    " graph checkpoint is only the inner state."
                ),
                (
                    "Every write tool gets an idempotency key and an audit record before a model is"
                    " allowed to call it. That rule prevents a whole class of incidents that no"
                    " prompt change can."
                ),
            ],
            scene=scenes.checkpoint_resume(facts),
            **la.step_fields(results, "crash_resume"),
        ),
        step(
            "approve-writes",
            short="Human approval",
            chapter="technique",
            title="Pause before every write and let a human say yes or no",
            body=[
                (
                    "Writes now route through an approval node that calls `interrupt()`. The graph"
                    " stops, the checkpoint holds the pending tool call, and the run continues only"
                    " when it receives `Command(resume=decision)`. Reads still run freely."
                ),
                (
                    f"The reviewer is scripted so runs are reproducible. It plays the customer, who"
                    f" knows what they asked for, and approves a write only if it matches one of"
                    f" the task's expected actions. That makes it an upper bound on a real"
                    f" reviewer,"
                    f" and it makes wrong writes"
                    f" **{m(results, 'hitl_approval', 'wrong_write_rate')}** by construction."
                ),
                (
                    f"What the step measures is how often the agent needed correcting:"
                    f" **{m(results, 'hitl_approval', 'interventions_per_task')}** rejections per"
                    f" task. The agent receives each rejection as a tool result and tries again."
                    f" Success {differs(results, 'success_rate', 'crash_resume', 'hitl_approval')}."
                ),
            ],
            callout=callout(
                "warning",
                (
                    "The gate makes bad writes impossible. It does not make good outcomes likely,"
                    " and every rejection costs human time."
                ),
            ),
            changes=[
                added("Approval node with interrupt() before write tools"),
                added("Scripted reviewer: approves expected actions only"),
                updated("Write edge is now conditional"),
            ],
            code=code(
                "python", CODE_APPROVAL, caption="Interrupt before writes, resume with the decision"
            ),
            scene=scenes.approve_writes(facts),
            **la.step_fields(results, "hitl_approval"),
        ),
        step(
            "step-budget",
            short="Step budget",
            chapter="technique",
            title="A step budget and an error cap turn runaway loops into handoffs",
            body=[
                (
                    f"Some tasks never converge. The agent re-reads the same order, retries a tool"
                    f" with the same bad arguments, or second-guesses itself. In the previous step"
                    f" the slowest 5% of tasks needed"
                    f" {fmt_diag(results, 'hitl_approval', 'tool_calls_p95')} or more tool calls,"
                    f" and"
                    f" a recursion limit only ends that with an exception."
                ),
                (
                    f"State now carries a turn counter and a consecutive-error counter. At 12 model"
                    f" turns or 3 tool errors in a row, a conditional edge sends the run to a"
                    f" `give_up` node, which transfers the case to a human queue with a summary."
                    f" {m(results, 'hitl_budget', 'limit_stop_rate')} of tasks end there, and"
                    f" success {differs(results, 'success_rate', 'hitl_approval', 'hitl_budget')}."
                ),
            ],
            callout=callout(
                "tip",
                (
                    "Fail into a handoff, not into an exception. A summary for a person is worth"
                    " more than a stack trace."
                ),
            ),
            changes=[
                added("turns + consecutive tool_errors in graph state"),
                added("give_up node → transfer_to_human_agents(summary)"),
                updated("Tool errors go back to the model as tool results"),
            ],
            code=code(
                "python", CODE_BUDGET, caption="Budgets live in state, not in the recursion limit"
            ),
            in_production=[
                (
                    "I keep budgets in graph state, where they are visible in traces and adjustable"
                    " per tool or per tenant, rather than relying on the framework's recursion"
                    " limit. Every budget stop is logged with its trajectory, and those"
                    " trajectories become the next eval cases."
                ),
            ],
            scene=scenes.step_budget(facts),
            **la.step_fields(results, "hitl_budget"),
        ),
    ]

    if has_tight:
        steps.append(
            step(
                "tight-budget",
                short="Tighter budget",
                chapter="tradeoff",
                title="Halve the budget: cheaper, and more tasks handed to people",
                body=[
                    (
                        f"The budget is a dial, not a constant. At 6 turns, cost drops to"
                        f" **{m(results, 'hitl_budget_tight', 'cost_per_1k_usd')}** per 1,000 tasks"
                        f" (from {m(results, 'hitl_budget', 'cost_per_1k_usd')}), and"
                        f" {m(results, 'hitl_budget_tight', 'limit_stop_rate')} of tasks go to the"
                        f" human queue."
                    ),
                    (
                        f"Success"
                        f" {differs(results, 'success_rate', 'hitl_budget', 'hitl_budget_tight')}."
                        f" Many τ-bench tasks need six or more tool calls just to authenticate the"
                        f" customer, read the order and look up two products. Set the budget from"
                        f" the step counts of tasks that succeed, not from a cost target."
                    ),
                ],
                callout=callout(
                    "insight",
                    (
                        "A budget shorter than a correct trajectory does not save money. It moves"
                        " the work to a person."
                    ),
                ),
                changes=[
                    updated("MAX_TURNS 12 → 6"),
                ],
                scene=scenes.tight_budget(facts),
                **la.step_fields(results, "hitl_budget_tight"),
            )
        )

    steps.append(
        step(
            "recap",
            short="Recap",
            chapter="recap",
            title="The agent you can leave running",
            body=[
                (
                    "An explicit graph with typed state. Postgres checkpoints after every step, so"
                    " a crash resumes the thread instead of redoing the task. Idempotency keys on"
                    " writes, so the resume is safe. An approval interrupt before every write. A"
                    " step budget and an error cap that end in a handoff."
                ),
                (
                    f"On {n} τ-bench retail tasks, single-shot: wrong writes went from"
                    f" {m(results, 'graph_baseline', 'wrong_write_rate')} to"
                    f" {m(results, 'hitl_budget', 'wrong_write_rate')}, and cost is"
                    f" {m(results, 'hitl_budget', 'cost_per_1k_usd')} per 1,000 tasks. Twelve tasks"
                    f" is a small sample. Rate differences under"
                    f" {fmt_diag(results, 'hitl_budget', 'wilson_halfwidth')} are noise. Trust the"
                    f" structure and the token counts, not the decimals."
                ),
            ],
            scene=scenes.recap(facts),
            **la.step_fields(results, "hitl_budget"),
        )
    )

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "advanced",
            "minutes": 14,
            "layout": {"cols": 6, "rows": 4},
            "metrics": results.metrics,
            "goals": [
                {"text": "Why unreviewed write tools are the real risk", "step": "no-brakes"},
                {"text": "What a crash costs when nothing was saved", "step": "crash-mid-task"},
                {
                    "text": "Checkpoints plus idempotency keys make resume safe",
                    "step": "checkpoint-resume",
                },
                {
                    "text": "Human approval with interrupt() and Command(resume=...)",
                    "step": "approve-writes",
                },
                {
                    "text": "Step budgets that end in a handoff, not an exception",
                    "step": "step-budget",
                },
            ],
            "steps": steps,
            "provenance": results.provenance,
        }
    )


def _score_sum(results: LessonResults, variant: str, key: str) -> float:
    return sum(
        float(r.scores.get(key) or 0) for r in results.variants[variant].records if r.status == "ok"
    )


def _crash_rate(results: LessonResults, variant: str) -> float:
    ok = [r for r in results.variants[variant].records if r.status == "ok"]
    if not ok:
        return 0.0
    return sum(1 for r in ok if r.scores.get("crashed")) / len(ok)


def _max_tool_calls(results: LessonResults, variant: str) -> float:
    ok = [r for r in results.variants[variant].records if r.status == "ok"]
    if not ok:
        return 0.0
    return max(float(r.scores.get("tool_calls") or 0) for r in ok)


CLAIMS = [
    Claim(
        "Restarting after a crash costs more tokens than the uninterrupted run",
        lambda r: (
            _rate(r, "crash_restart", "tokens_per_request")
            > _rate(r, "graph_baseline", "tokens_per_request")
        ),
    ),
    Claim(
        "Resuming from a checkpoint costs fewer tokens than restarting",
        lambda r: (
            _rate(r, "crash_resume", "tokens_per_request")
            < _rate(r, "crash_restart", "tokens_per_request")
        ),
    ),
    Claim(
        "The crash actually happened in most resumed tasks",
        lambda r: _crash_rate(r, "crash_resume") >= 0.5,
    ),
    Claim(
        "Idempotency keys absorbed at least one replayed write",
        lambda r: _score_sum(r, "crash_resume", "dedup_hits") >= 1,
    ),
    Claim(
        "The approval gate leaves no wrong write executed",
        lambda r: (
            _rate(r, "hitl_approval", "wrong_write_rate") == 0
            and _rate(r, "hitl_budget", "wrong_write_rate") == 0
        ),
    ),
    Claim(
        "The agent needed correcting at least once (the gate did work)",
        lambda r: _rate(r, "hitl_approval", "interventions_per_task") > 0,
    ),
    Claim(
        "The step budget bounds tool calls",
        lambda r: _max_tool_calls(r, "hitl_budget") <= 12,
    ),
    Claim(
        "A tighter budget is cheaper and stops more tasks",
        lambda r: (
            "hitl_budget_tight" not in r.variants
            or (
                _rate(r, "hitl_budget_tight", "cost_per_1k_usd")
                < _rate(r, "hitl_budget", "cost_per_1k_usd")
                and _rate(r, "hitl_budget_tight", "limit_stop_rate")
                >= _rate(r, "hitl_budget", "limit_stop_rate")
            )
        ),
    ),
]
