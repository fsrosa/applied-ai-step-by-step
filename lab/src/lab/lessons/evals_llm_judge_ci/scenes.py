"""Scene builders for each step. Numbers and payloads arrive already formatted."""

from __future__ import annotations

from dataclasses import dataclass

from lesson_contract import Badge, Scene
from lesson_contract.authoring import badge, entity, flow, link, scene, sequence
from lesson_contract.models import EntityStatus, Flow, FlowKind


@dataclass(frozen=True)
class SceneFacts:
    n: str  # "83"
    items: str  # "166"
    naive_catch: str
    naive_fa: str
    faith_catch: str
    faith_fa: str
    faith_calls: str
    rubric_catch: str
    rubric_fa: str
    v1_faithful: str
    v2_faithful: str
    rerun_faithful: str
    drop_v2: str  # absolute points, no sign
    gate_fail_badge: str
    pair_payload: str  # unfaithful summary for calibration
    verdict_payload: str  # judge detail for that summary
    miss_kind: FlowKind  # error if naive missed, else response
    miss_payload: str  # faithfulness miss detail
    rubric_payload: str
    article_lead: str
    v1_summary: str
    v2_fail_summary: str
    v1_pass_label: str  # "passes" | "fails"
    calibrated: bool


def vibe_check(_: SceneFacts) -> Scene:
    return scene(
        entities=[
            entity("dev", "human", "Developer", 0, 1, status="active"),
            entity(
                "prompt",
                "document",
                "Prompt v2",
                2,
                0,
                status="warning",
                badges=[badge("changed", "warning")],
            ),
            entity(
                "summarizer", "llm", "Summarizer", 2, 1, sublabel="via LiteLLM", status="active"
            ),
            entity(
                "samples",
                "document",
                "3 example outputs",
                4,
                1,
                badges=[badge("looks good", "good")],
            ),
            entity("prod", "generic", "Production", 5, 1, badges=[badge("shipped v2")]),
        ],
        links=[
            link("dev", "summarizer", id="dev-summarizer"),
            link(
                "prompt", "summarizer", id="prompt-summarizer", arrow="none", label="system prompt"
            ),
            link("summarizer", "samples", id="summarizer-samples"),
            link("samples", "prod", id="samples-prod"),
        ],
        flows=sequence(
            flow("try", "dev", "summarizer", label="3 articles"),
            flow("out", "summarizer", "samples", kind="response"),
            flow("ship", "samples", "prod", kind="event", label="merge"),
        ),
    )


def _calibration(
    f: SceneFacts,
    *,
    judge_sublabel: str,
    judge_badges: list[Badge],
    agreement_badges: list[Badge],
    verdict_flow: tuple[str, FlowKind, str | None],
) -> Scene:
    vid, vkind, vpayload = verdict_flow
    return scene(
        entities=[
            entity(
                "humans",
                "human",
                "Expert raters",
                0,
                0,
                sublabel="3 raters, 1-5 consistency",
            ),
            entity(
                "dataset",
                "dataset",
                "SummEval",
                0,
                1,
                sublabel=f"{f.n} articles, {f.items} summaries",
                status="active",
            ),
            entity(
                "judge",
                "evaluator",
                "Judge",
                2,
                1,
                sublabel=judge_sublabel,
                status="active",
                badges=judge_badges,
            ),
            entity(
                "agreement",
                "validator",
                "Agreement check",
                2,
                0,
                status="active",
                badges=agreement_badges,
            ),
        ],
        links=[
            link("dataset", "judge", id="dataset-judge", label="article + summary"),
            link("humans", "agreement", id="humans-agreement", label="expert labels"),
            link("judge", "agreement", id="judge-agreement", label="verdicts"),
        ],
        flows=sequence(
            flow("pair", "dataset", "judge", payload=f.pair_payload),
            flow(vid, "judge", "agreement", kind=vkind, payload=vpayload),
            flow("labels", "humans", "agreement", kind="event", label="expert mean 1.0"),
        ),
    )


def naive_judge(f: SceneFacts) -> Scene:
    return _calibration(
        f,
        judge_sublabel="one-line prompt",
        judge_badges=[],
        agreement_badges=[
            badge(f"{f.naive_catch} caught", "info"),
            badge(f"{f.naive_fa} false alarms", "info"),
        ],
        verdict_flow=("verdict", f.miss_kind, f.verdict_payload),
    )


def off_the_shelf(f: SceneFacts) -> Scene:
    return _calibration(
        f,
        judge_sublabel="DeepEval Faithfulness",
        judge_badges=[badge(f"{f.faith_calls} calls / item", "warning")],
        agreement_badges=[
            badge(f"{f.faith_catch} caught", "info"),
            badge(f"{f.faith_fa} false alarms", "info"),
        ],
        verdict_flow=("claims", "error", f.miss_payload),
    )


def rubric_judge(f: SceneFacts) -> Scene:
    return _calibration(
        f,
        judge_sublabel="G-Eval rubric",
        judge_badges=[badge("calibrated", "good")] if f.calibrated else [],
        agreement_badges=[
            badge(f"{f.rubric_catch} caught", "info"),
            badge(f"{f.rubric_fa} false alarms", "info"),
        ],
        verdict_flow=("verdict", "response", f.rubric_payload),
    )


def _pipeline(
    f: SceneFacts,
    *,
    prompt_label: str,
    prompt_status: EntityStatus,
    prompt_badges: list[Badge],
    gate_status: EntityStatus | None,
    gate_badges: list[Badge],
    gate_sublabel: str | None,
    agreement_status: EntityStatus,
    flows: list[Flow],
    idle: bool = False,
) -> Scene:
    entities = [
        entity(
            "dataset",
            "dataset",
            "SummEval",
            0,
            1,
            sublabel=f"{f.n} CNN/DM articles",
            status="idle" if idle else "active",
        ),
        entity(
            "prompt",
            "document",
            prompt_label,
            2,
            0,
            status=prompt_status,
            badges=prompt_badges,
        ),
        entity(
            "summarizer",
            "llm",
            "Summarizer",
            2,
            1,
            sublabel="via LiteLLM",
            status="idle" if idle else "active",
        ),
        entity(
            "judge",
            "evaluator",
            "Judge",
            4,
            1,
            sublabel="G-Eval rubric",
            status="idle" if idle else "active",
        ),
        entity(
            "agreement",
            "validator",
            "Agreement check",
            4,
            0,
            status=agreement_status,
            badges=[badge(f"{f.rubric_catch} caught", "info")],
        ),
    ]
    links = [
        link("dataset", "summarizer", id="dataset-summarizer"),
        link("prompt", "summarizer", id="prompt-summarizer", arrow="none", label="system prompt"),
        link("summarizer", "judge", id="summarizer-judge"),
        link("judge", "agreement", id="judge-agreement", label="verdicts", style="muted"),
    ]
    if gate_status is not None:
        entities += [
            entity(
                "gate",
                "generic",
                "CI gate",
                5,
                1,
                status=gate_status,
                sublabel=gate_sublabel,
                badges=gate_badges,
            ),
            entity(
                "baseline",
                "database",
                "Baseline verdicts",
                5,
                2,
                sublabel=f"v1, {f.n} verdicts",
                status="idle" if idle else "active",
            ),
        ]
        links += [
            link("judge", "gate", id="judge-gate", arrow="both"),
            link("baseline", "gate", id="baseline-gate", arrow="both"),
        ]
    return scene(entities=entities, links=links, flows=flows)


def baseline(f: SceneFacts) -> Scene:
    return _pipeline(
        f,
        prompt_label="Prompt v1",
        prompt_status="idle",
        prompt_badges=[],
        gate_status=None,
        gate_badges=[],
        gate_sublabel=None,
        agreement_status="idle",
        flows=sequence(
            flow("article", "dataset", "summarizer", payload=f.article_lead),
            flow("summary", "summarizer", "judge", payload=f.v1_summary),
            flow(
                "score",
                "judge",
                "agreement",
                kind="event",
                label=f.v1_pass_label,
            ),
        ),
    )


def gate_catches(f: SceneFacts) -> Scene:
    return _pipeline(
        f,
        prompt_label="Prompt v2",
        prompt_status="warning",
        prompt_badges=[badge("changed", "warning")],
        gate_status="error",
        gate_badges=[badge(f.gate_fail_badge, "bad")],
        gate_sublabel="McNemar, 5 pt",
        agreement_status="idle",
        flows=sequence(
            flow("article", "dataset", "summarizer", payload=f.article_lead),
            flow("summary", "summarizer", "judge", payload=f.v2_fail_summary),
            [
                flow(
                    "verdicts",
                    "judge",
                    "gate",
                    kind="error",
                    label=f"{f.v2_faithful} faithful: blocked",
                ),
                flow(
                    "base",
                    "baseline",
                    "gate",
                    kind="request",
                    label=f"v1: {f.v1_faithful} faithful",
                ),
            ],
        ),
    )


def noise_floor(f: SceneFacts) -> Scene:
    return _pipeline(
        f,
        prompt_label="Prompt v1",
        prompt_status="idle",
        prompt_badges=[],
        gate_status="active",
        gate_badges=[badge("pass", "good")],
        gate_sublabel="McNemar, 5 pt",
        agreement_status="idle",
        flows=sequence(
            flow("article", "dataset", "summarizer", payload=f.article_lead),
            flow("summary", "summarizer", "judge", payload=f.v1_summary),
            [
                flow(
                    "verdicts",
                    "judge",
                    "gate",
                    kind="response",
                    label=f"{f.rerun_faithful} faithful: pass",
                ),
                flow(
                    "base",
                    "baseline",
                    "gate",
                    kind="request",
                    label=f"v1: {f.v1_faithful} faithful",
                ),
            ],
        ),
    )


def recap(f: SceneFacts) -> Scene:
    return _pipeline(
        f,
        prompt_label="Prompt v1",
        prompt_status="idle",
        prompt_badges=[],
        gate_status="idle",
        gate_badges=[badge("blocks v2", "good")],
        gate_sublabel="McNemar, 5 pt",
        agreement_status="idle",
        idle=True,
        flows=sequence(flow("article", "dataset", "summarizer")),
    )
