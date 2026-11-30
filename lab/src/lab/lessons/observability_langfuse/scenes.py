"""Scene builders for observability-langfuse (contract authoring helpers)."""

from __future__ import annotations

from lesson_contract import Scene
from lesson_contract.authoring import badge, entity, flow, link, scene

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lessons.observability_langfuse.outputs import TriageOutput


def _fmt(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _output(record: SampleRecord) -> TriageOutput:
    return TriageOutput.model_validate(record.output)


def _anchor(results: LessonResults, variant: str) -> SampleRecord:
    def prefer(r: SampleRecord) -> bool:
        return r.status == "ok" and r.stratum == "card_arrival"

    try:
        return la.example(results, variant, where=lambda r: r.traced and prefer(r))
    except LookupError:
        pass
    try:
        return la.example(results, variant, where=prefer)
    except LookupError:
        return la.example(results, variant, where=lambda r: r.status == "ok")


def _payload(text: str | None) -> str:
    return la.truncate_payload(text or "")


def _base(
    *,
    prompt_sub: str | None = None,
    prompt_status: str = "idle",
    codeprompt: bool = True,
    codeprompt_status: str = "idle",
    show_trace: bool = False,
    app_status: str = "active",
    app_badge: str | None = None,
    app_badge_tone: str = "neutral",
    langfuse_badge: str | None = None,
    langfuse_tone: str = "neutral",
    trace_badges: list | None = None,
) -> list:
    entities = [
        entity("query", "client", "Customer message", 0, 1, sublabel="Banking77"),
        entity(
            "app",
            "service",
            "Triage app",
            1,
            1,
            status=app_status,  # type: ignore[arg-type]
            sublabel="classify → draft",
            badges=[badge(app_badge, app_badge_tone)] if app_badge else (),  # type: ignore[arg-type]
        ),
        entity("gateway", "gateway", "LiteLLM", 3, 1),
        entity("llm", "llm", "LLM", 5, 1, sublabel="via OpenCode"),
        entity(
            "langfuse",
            "observability",
            "Langfuse",
            3,
            0,
            sublabel="self-hosted v4",
            badges=[badge(langfuse_badge, langfuse_tone)] if langfuse_badge else (),  # type: ignore[arg-type]
        ),
    ]
    if codeprompt:
        entities.append(
            entity(
                "codeprompt",
                "document",
                "Prompt in code",
                1,
                2,
                status=codeprompt_status,  # type: ignore[arg-type]
                sublabel="classifier v2",
            )
        )
    if prompt_sub is not None:
        tone = "good" if prompt_status == "active" else "neutral"
        entities.append(
            entity(
                "prompt",
                "document",
                "Classifier prompt",
                1,
                0,
                status=prompt_status,  # type: ignore[arg-type]
                sublabel=prompt_sub,
                badges=[badge("production", tone)],
            )
        )
    if show_trace:
        entities.append(
            entity(
                "trace",
                "document",
                "Trace view",
                5,
                0,
                status="active",
                badges=trace_badges or (),
            )
        )
    return entities


def _skeleton(message: str, intent: str, reply: str, *, start: int = 0) -> list:
    return [
        flow("msg", "query", "app", kind="request", order=start, payload=_payload(message)),
        flow(
            "classify",
            "app",
            "gateway",
            "llm",
            kind="request",
            order=start + 1,
            label="classify",
        ),
        flow(
            "intent",
            "llm",
            "gateway",
            "app",
            kind="response",
            order=start + 2,
            payload=_payload(intent),
        ),
        flow(
            "draft",
            "app",
            "gateway",
            "llm",
            kind="request",
            order=start + 3,
            label="draft",
        ),
        flow(
            "reply",
            "llm",
            "gateway",
            "app",
            kind="response",
            order=start + 4,
            payload=_payload(reply),
        ),
        flow(
            "reply-out",
            "app",
            "query",
            kind="response",
            order=start + 5,
            payload=_payload(reply),
        ),
    ]


def _links(
    *,
    app_langfuse: bool = False,
    prompt: bool = False,
    codeprompt: bool = True,
    app_langfuse_label: str = "spans (OTel)",
) -> list:
    links = [
        link("query", "app", id="query-app"),
        link("app", "gateway", id="app-gateway"),
        link("gateway", "llm", id="gateway-llm"),
        link(
            "gateway",
            "langfuse",
            id="gateway-langfuse",
            style="dashed",
            arrow="end",
            label="callback",
        ),
    ]
    if app_langfuse:
        links.append(
            link(
                "app",
                "langfuse",
                id="app-langfuse",
                style="dashed",
                arrow="end",
                label=app_langfuse_label,
            )
        )
        links.append(link("langfuse", "trace", id="langfuse-trace", arrow="end"))
    if prompt:
        links.append(link("prompt", "app", id="prompt-app", arrow="end", label="get_prompt"))
        links.append(
            link("prompt", "langfuse", id="prompt-langfuse", arrow="none", label="managed in")
        )
    if codeprompt:
        links.append(
            link("codeprompt", "app", id="codeprompt-app", arrow="end", label="hard-coded")
        )
    return links


def scene_incident(results: LessonResults) -> Scene:
    rec = _anchor(results, "v2_gateway_only")
    out = _output(rec)
    loose = max(
        int(
            sum(
                float(r.scores.get("generations") or 0)
                for r in results.variants["v2_gateway_only"].records
                if r.status == "ok"
            )
        ),
        len(results.variants["v2_gateway_only"].records) * 2,
    )
    return scene(
        entities=_base(
            codeprompt=True,
            codeprompt_status="warning",
            app_status="warning",
            app_badge=f"p95 {_fmt(results, 'v2_gateway_only', 'latency_p95_ms')}",
            app_badge_tone="bad",
            langfuse_badge=f"{loose} loose calls",
            langfuse_tone="warning",
        ),
        links=_links(app_langfuse=False, codeprompt=True),
        flows=[
            *_skeleton(rec.sample_id, out.classifier_raw or "", out.reply or ""),
            flow("log", "gateway", "langfuse", kind="event", order=6, label="1 trace per call"),
        ],
    )


def scene_traces(results: LessonResults) -> Scene:
    rec = _anchor(results, "v2_traced")
    out = _output(rec)
    return scene(
        entities=_base(
            codeprompt=True,
            show_trace=True,
            langfuse_badge=f"{_fmt(results, 'v2_traced', 'traced_share')} traced",
            langfuse_tone="good",
            trace_badges=[
                badge(f"classify {_fmt(results, 'v2_traced', 'classify_p50_ms')}", "warning"),
                badge(f"draft {_fmt(results, 'v2_traced', 'draft_p50_ms')}", "neutral"),
            ],
        ),
        links=_links(app_langfuse=True, codeprompt=True),
        flows=[
            *_skeleton(rec.sample_id, out.classifier_raw or "", out.reply or ""),
            flow("spans", "app", "langfuse", kind="event", order=6, label="trace triage"),
            flow("gen", "gateway", "langfuse", kind="event", order=6, label="nested generations"),
            flow("view", "langfuse", "trace", kind="event", order=7),
        ],
    )


def scene_cost(results: LessonResults) -> Scene:
    mean_cost = None
    values = [
        float(v)
        for r in results.variants["v2_traced"].records
        if r.status == "ok"
        and (v := r.scores.get("trace_cost_usd")) is not None
        and isinstance(v, int | float)
        and not isinstance(v, bool)
    ]
    if values:
        mean_cost = sum(values) / len(values)
    cost_share = results.variants["v2_traced"].diagnostics.get("classify_cost_share")
    share_txt = f"{round(float(cost_share) * 100)}%" if isinstance(cost_share, int | float) else "—"
    cost_txt = f"${mean_cost:.4f}" if mean_cost is not None else "—"
    return scene(
        entities=_base(
            codeprompt=True,
            codeprompt_status="muted",
            show_trace=True,
            langfuse_badge=f"{_fmt(results, 'v2_traced', 'traced_share')} traced",
            langfuse_tone="good",
            trace_badges=[
                badge(f"cost/trace {cost_txt}", "info"),
                badge(f"classify {share_txt}", "warning"),
            ],
        ),
        links=_links(app_langfuse=True, codeprompt=True),
        flows=[flow("view", "langfuse", "trace", kind="event", order=0, label="cost per trace")],
    )


def scene_prompts(results: LessonResults) -> Scene:
    rec = _anchor(results, "v2_managed")
    out = _output(rec)
    return scene(
        entities=_base(
            codeprompt=False,
            prompt_sub="version 2",
            prompt_status="warning",
            show_trace=True,
            trace_badges=[
                badge(f"classify {_fmt(results, 'v2_managed', 'classify_p50_ms')}", "warning"),
                badge("prompt v2", "neutral"),
            ],
        ),
        links=_links(app_langfuse=True, prompt=True, codeprompt=False),
        flows=[
            flow("fetch", "prompt", "app", kind="response", order=0, label="get_prompt (cached)"),
            *_skeleton(
                rec.sample_id,
                out.classifier_raw or out.reasoning or "",
                out.reply or "",
                start=1,
            ),
        ],
    )


def scene_rollback(results: LessonResults) -> Scene:
    rec = _anchor(results, "v1_managed")
    out = _output(rec)
    return scene(
        entities=_base(
            codeprompt=False,
            prompt_sub="version 1",
            prompt_status="active",
            app_status="idle",
            show_trace=True,
            trace_badges=[
                badge(f"classify {_fmt(results, 'v1_managed', 'classify_p50_ms')}", "good"),
                badge("prompt v1", "neutral"),
            ],
        ),
        links=_links(app_langfuse=True, prompt=True, codeprompt=False),
        flows=[
            flow("fetch", "prompt", "app", kind="response", order=0, label="get_prompt (cached)"),
            *_skeleton(rec.sample_id, out.classifier_raw or "", out.reply or "", start=1),
        ],
    )


def scene_sampling(results: LessonResults) -> Scene:
    return scene(
        entities=_base(
            codeprompt=False,
            prompt_sub="version 1",
            prompt_status="active",
            app_status="idle",
            show_trace=True,
            langfuse_badge=f"{_fmt(results, 'v1_sampled_25', 'traced_share')} traced",
            langfuse_tone="warning",
            trace_badges=[
                badge(f"classify {_fmt(results, 'v1_sampled_25', 'classify_p50_ms')}", "good"),
                badge("prompt v1", "neutral"),
            ],
        ),
        links=_links(
            app_langfuse=True,
            prompt=True,
            codeprompt=False,
            app_langfuse_label="spans (25%)",
        ),
        flows=[
            flow("spans", "app", "langfuse", kind="event", order=6, label="sampled 1 in 4"),
        ],
    )


def scene_recap(results: LessonResults) -> Scene:
    return scene(
        entities=_base(
            codeprompt=False,
            prompt_sub="version 1",
            prompt_status="idle",
            app_status="idle",
            show_trace=True,
        ),
        links=_links(app_langfuse=True, prompt=True, codeprompt=False),
        flows=[flow("msg", "query", "app", kind="request", order=0)],
    )
