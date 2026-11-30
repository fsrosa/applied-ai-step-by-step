"""Six measured variants: baseline → crash restart/resume → HITL approval → budgets."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langgraph.errors import GraphRecursionError
from langgraph.types import Command

from lab.lesson_api import CallEstimate, FnVariant, RunContext
from lab.lessons.langgraph_agent_hitl.crash import SimulatedCrash
from lab.lessons.langgraph_agent_hitl.dataset import RetailTask, wrap_brief
from lab.lessons.langgraph_agent_hitl.graph import (
    LAB_ADDENDUM,
    GraphOptions,
    build_graph,
    final_reply_from_state,
    initial_state,
    tool_schemas_for_bind,
)
from lab.lessons.langgraph_agent_hitl.resources import HitlResources
from lab.lessons.langgraph_agent_hitl.reviewer import decide
from lab.lessons.langgraph_agent_hitl.scoring import HitlOutput
from lab.lessons.langgraph_agent_hitl.store import store_hash

# Spec §7.2 assumptions (replaced by probe): ~9 calls, ~6.5k prompt, ~120 completion, 80% cached.
_PROMPT = 6500
_COMPLETION = 120
_CALLS = 9
_CACHED_SHARE = 0.80


def _estimate_fn(multiplier: float) -> Any:
    cached = int(_PROMPT * _CACHED_SHARE)
    calls = max(1, round(_CALLS * multiplier))

    def estimate(task: RetailTask) -> Sequence[CallEstimate]:
        del task
        return [
            CallEstimate(
                prompt_tokens=_PROMPT,
                completion_tokens=_COMPLETION,
                role="generator",
                cached_prompt_tokens=cached,
            )
            for _ in range(calls)
        ]

    return estimate


def _bound_model(ctx: RunContext) -> Any:
    return ctx.chat_model("generator", temperature=0, max_tokens=512).bind_tools(
        tool_schemas_for_bind(), parallel_tool_calls=False
    )


def _thread_id(ctx: RunContext, task: RetailTask, attempt: int) -> str:
    # config_hash is on the run context when available; fall back to sample id.
    prefix = getattr(ctx, "config_hash", None) or "hitl"
    return f"{prefix}:{task.id}:{attempt}"


def _config(
    ctx: RunContext, task: RetailTask, attempt: int, options: GraphOptions
) -> dict[str, Any]:
    return {
        "configurable": {"thread_id": _thread_id(ctx, task, attempt)},
        "recursion_limit": options.recursion_limit,
        "callbacks": [ctx.tools.langchain_callback()],
    }


async def _drain_interrupts(
    app: Any,
    out: dict[str, Any],
    cfg: dict[str, Any],
    task: RetailTask,
) -> dict[str, Any]:
    while True:
        interrupts = out.get("__interrupt__") if isinstance(out, dict) else None
        if not interrupts:
            return out
        pending = interrupts[0].value if hasattr(interrupts[0], "value") else interrupts[0]
        decision = decide(pending, task.expected_writes)
        out = await app.ainvoke(
            Command(resume={"approved": decision.approved, "reason": decision.reason}),
            cfg,
        )


def _to_output(
    *,
    bundle: Any,
    messages: Sequence[Any],
    crashed: bool,
    gated: bool,
) -> HitlOutput:
    acc = bundle.acc
    return HitlOutput(
        final_reply=final_reply_from_state(messages),
        executed_writes=tuple(acc.executed_writes),
        tool_calls=float(acc.tool_calls),
        interventions=float(acc.interventions) if gated else None,
        stop_reason=acc.stop_reason,
        crashed=crashed,
        dedup_hits=float(acc.dedup_hits),
        store_hash=store_hash(bundle.store.data),
        tool_errors=float(acc.tool_errors_total),
        give_up_summary=acc.give_up_summary,
        pending_proposals=tuple(acc.pending_proposals),
    )


async def _run_once(
    task: RetailTask,
    ctx: RunContext,
    resources: HitlResources,
    options: GraphOptions,
    *,
    attempt: int,
    store: Any | None = None,
    input_state: Any | None = None,
) -> tuple[Any, dict[str, Any], bool]:
    """Returns (bundle, final_state_or_partial, crashed)."""
    working = store if store is not None else resources.snapshot.fresh()
    model = _bound_model(ctx)
    system = resources.wiki + LAB_ADDENDUM
    # interrupt() needs a checkpointer; crash_restart deliberately has none (fresh thread).
    checkpointer = resources.checkpointer if options.approval else None

    bundle = build_graph(
        model=model,
        store=working,
        options=options,
        system_prompt=system,
        checkpointer=checkpointer,
    )
    cfg = _config(ctx, task, attempt, options)
    payload = (
        input_state if input_state is not None else initial_state(wrap_brief(task.instruction))
    )
    crashed = False
    try:
        out = await bundle.app.ainvoke(payload, cfg)
        out = await _drain_interrupts(bundle.app, out, cfg, task)
    except SimulatedCrash:
        crashed = True
        return bundle, {}, crashed
    except GraphRecursionError:
        bundle.acc.stop_reason = "recursion_limit"
        # Best-effort: no messages available from the exception path.
        return bundle, {"messages": []}, False
    return bundle, out if isinstance(out, dict) else {"messages": []}, crashed


async def _run_baseline(
    task: RetailTask, ctx: RunContext, resources: HitlResources, options: GraphOptions
) -> HitlOutput:
    bundle, state, crashed = await _run_once(task, ctx, resources, options, attempt=0)
    return _to_output(
        bundle=bundle,
        messages=state.get("messages", []),
        crashed=crashed,
        gated=options.approval,
    )


async def graph_baseline(task: RetailTask, ctx: RunContext, resources: HitlResources) -> HitlOutput:
    return await _run_baseline(task, ctx, resources, GraphOptions())


async def crash_restart(task: RetailTask, ctx: RunContext, resources: HitlResources) -> HitlOutput:
    options = GraphOptions(crash=True)
    store = resources.snapshot.fresh()
    bundle, state, crashed = await _run_once(task, ctx, resources, options, attempt=0, store=store)
    if not crashed:
        return _to_output(
            bundle=bundle, messages=state.get("messages", []), crashed=False, gated=False
        )
    # Restart from scratch on a NEW thread against the already-mutated store.
    options2 = GraphOptions(crash=False)  # at most one crash per task
    bundle2, state2, _ = await _run_once(task, ctx, resources, options2, attempt=1, store=store)
    # Merge accounting across attempts.
    bundle2.acc.tool_calls += bundle.acc.tool_calls
    bundle2.acc.executed_writes = [*bundle.acc.executed_writes, *bundle2.acc.executed_writes]
    bundle2.acc.dedup_hits += bundle.acc.dedup_hits
    bundle2.acc.tool_errors_total += bundle.acc.tool_errors_total
    return _to_output(
        bundle=bundle2, messages=state2.get("messages", []), crashed=True, gated=False
    )


async def crash_resume(task: RetailTask, ctx: RunContext, resources: HitlResources) -> HitlOutput:
    options = GraphOptions(crash=True)
    store = resources.snapshot.fresh()
    model = _bound_model(ctx)
    system = resources.wiki + LAB_ADDENDUM
    bundle = build_graph(
        model=model,
        store=store,
        options=options,
        system_prompt=system,
        checkpointer=resources.checkpointer,
    )
    cfg = _config(ctx, task, 0, options)
    crashed = False
    try:
        out = await bundle.app.ainvoke(initial_state(wrap_brief(task.instruction)), cfg)
        out = await _drain_interrupts(bundle.app, out, cfg, task)
    except SimulatedCrash:
        crashed = True
        # Resume the same thread from the last checkpoint (None input).
        options_resume = GraphOptions(crash=False)
        bundle2 = build_graph(
            model=_bound_model(ctx),
            store=store,
            options=options_resume,
            system_prompt=system,
            checkpointer=resources.checkpointer,
        )
        # Reuse the same accumulator fields by copying crash-side counters.
        bundle2.acc.tool_calls = bundle.acc.tool_calls
        bundle2.acc.executed_writes = list(bundle.acc.executed_writes)
        bundle2.acc.dedup_hits = bundle.acc.dedup_hits
        bundle2.acc.tool_errors_total = bundle.acc.tool_errors_total
        # Share the crash hook state already fired; keep store.
        out = await bundle2.app.ainvoke(None, cfg)
        out = await _drain_interrupts(bundle2.app, out, cfg, task)
        return _to_output(
            bundle=bundle2,
            messages=(out if isinstance(out, dict) else {}).get("messages", []),
            crashed=True,
            gated=False,
        )
    return _to_output(
        bundle=bundle,
        messages=(out if isinstance(out, dict) else {}).get("messages", []),
        crashed=crashed,
        gated=False,
    )


async def hitl_approval(task: RetailTask, ctx: RunContext, resources: HitlResources) -> HitlOutput:
    return await _run_baseline(task, ctx, resources, GraphOptions(approval=True))


async def hitl_budget(task: RetailTask, ctx: RunContext, resources: HitlResources) -> HitlOutput:
    return await _run_baseline(
        task, ctx, resources, GraphOptions(approval=True, max_turns=12, max_tool_errors=3)
    )


async def hitl_budget_tight(
    task: RetailTask, ctx: RunContext, resources: HitlResources
) -> HitlOutput:
    return await _run_baseline(
        task, ctx, resources, GraphOptions(approval=True, max_turns=6, max_tool_errors=3)
    )


VARIANTS = [
    FnVariant(
        id="graph_baseline",
        version="1",
        output_type=HitlOutput,
        fn=graph_baseline,
        expected_calls=float(_CALLS),
        estimate_fn=_estimate_fn(1.0),
    ),
    FnVariant(
        id="crash_restart",
        version="1",
        output_type=HitlOutput,
        fn=crash_restart,
        expected_calls=float(_CALLS) * 1.5,
        estimate_fn=_estimate_fn(1.5),
    ),
    FnVariant(
        id="crash_resume",
        version="1",
        output_type=HitlOutput,
        fn=crash_resume,
        expected_calls=float(_CALLS) * 1.05,
        estimate_fn=_estimate_fn(1.05),
    ),
    FnVariant(
        id="hitl_approval",
        version="1",
        output_type=HitlOutput,
        fn=hitl_approval,
        expected_calls=float(_CALLS) * 1.15,
        estimate_fn=_estimate_fn(1.15),
    ),
    FnVariant(
        id="hitl_budget",
        version="1",
        output_type=HitlOutput,
        fn=hitl_budget,
        expected_calls=float(_CALLS),
        estimate_fn=_estimate_fn(1.0),
    ),
    FnVariant(
        id="hitl_budget_tight",
        version="1",
        output_type=HitlOutput,
        fn=hitl_budget_tight,
        expected_calls=float(_CALLS) * 0.7,
        estimate_fn=_estimate_fn(0.7),
    ),
]
