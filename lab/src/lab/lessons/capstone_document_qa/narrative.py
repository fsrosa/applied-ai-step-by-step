"""Lesson assembly: prose, claims and scene facts from measured results (pure)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from lesson_contract import Lesson
from lesson_contract.authoring import added, callout, code, step, updated

from lab import authoring as la
from lab.domain.types import LessonResults, SampleRecord
from lab.lesson_api import Claim
from lab.lessons.capstone_document_qa import scenes
from lab.lessons.capstone_document_qa.metrics import RAGAS_VERSION
from lab.lessons.capstone_document_qa.scoring import IngestFacts, facts_from_output

LESSON_ID = "capstone-document-qa"
TITLE = "Capstone: document Q&A, end to end"
SUMMARY = (
    "Build a 'chat with this paper' assistant from PDF to cited answer: ingestion, hybrid"
    " retrieval, rerank, structured citations, abstention guardrails, evals and traces, each"
    " measured."
)

NAIVE_CODE = """\
chunks = fixed_windows(pdf_text(pdf), tokens, size=400, overlap=50)
hits = await store.search(embed(q), k=5, where={"paper_id": pid, "family": "fixed"})
reply = await ctx.chat("generator", free_text_messages(q, [h.text for h in hits]))
"""

CITED_CODE = """\
class CitedAnswer(BaseModel):
    answerable: bool
    answer: str
    citations: list[Literal["C1", "C2", "C3", "C4", "C5"]]

reply = await ctx.chat(
    "generator",
    cited_messages(question, chunks),
    response_format=CITED_ANSWER_FORMAT,  # json_schema, strict
)
answer = CitedAnswer.model_validate_json(reply.content)
"""

GUARD_CODE = """\
if max(rerank_scores) < tau:
    return abstain(reason="low_confidence")
for attempt in range(2):
    reply = await generate(question, chunks, error=error)
    errors = validate_citations(reply, context_ids, chunk_texts)
    if not errors:
        return reply
    error = "; ".join(errors)
return abstain(reason="invalid_citations")
"""

FAILURE_CODE = """\
def failure_class(sample, out, correct, evidence):
    if sample.stratum != "answerable":
        return None
    if not out.abstained and correct is not None and correct >= 0.5:
        return None
    if not evidence:
        return "unmapped"
    return "generation" if evidence & set(out.context_ids) else "retrieval"
"""


def _m(results: LessonResults, variant: str, metric: str) -> str:
    return la.fmt_metric(results, variant, metric)


def _rate(results: LessonResults, variant: str, key: str) -> str:
    return la.fmt_diag(results, variant, key, format="percent")


def _metric(results: LessonResults, variant: str, metric: str) -> float:
    value = results.variants[variant].metrics[metric]
    if value is None:
        raise ValueError(f"{variant}.{metric} was not measured")
    return value


def _diag_mean(results: LessonResults, variant: str, key: str) -> float:
    records = [r for r in results.variants[variant].records if r.status == "ok"]
    vals = [
        float(s)
        for r in records
        if (s := r.scores.get(key)) is not None and isinstance(s, int | float)
    ]
    return sum(vals) / len(vals) if vals else 0.0


def _output(record: SampleRecord) -> Mapping[str, Any]:
    raw = record.output
    return raw if isinstance(raw, Mapping) else {}


def _facts(results: LessonResults) -> IngestFacts:
    for variant in results.variants.values():
        for record in variant.records:
            if record.status == "ok":
                return facts_from_output(_output(record))
    return IngestFacts()


def _payload(text: str) -> str:
    return la.truncate_payload(text)


def _scene_facts(results: LessonResults) -> scenes.SceneFacts:
    facts = _facts(results)
    sample_size = str(results.variants["naive_rag"].sample_size)

    def first_unanswerable_answered() -> SampleRecord:
        return la.example(
            results,
            "naive_rag",
            where=lambda r: (
                r.stratum == "unanswerable"
                and float(r.scores.get("answered_unanswerable") or 0) == 1.0
            ),
        )

    def first_gated() -> SampleRecord:
        return la.example(
            results,
            "guarded",
            where=lambda r: float(r.scores.get("gated") or 0) == 1.0,
        )

    def first_cited_ok() -> SampleRecord:
        return la.example(
            results,
            "guarded",
            where=lambda r: (
                r.stratum == "answerable" and float(r.scores.get("citation_accuracy") or 0) == 1.0
            ),
        )

    bad = first_unanswerable_answered()
    bad_out = _output(bad)
    gated = first_gated()
    cited = first_cited_ok()
    cited_out = _output(cited)
    answer_obj = cited_out.get("answer") or {}
    if isinstance(answer_obj, Mapping):
        cited_payload = _payload(json.dumps(answer_obj, ensure_ascii=False))
    else:
        cited_payload = _payload(str(answer_obj))

    return scenes.SceneFacts(
        papers=str(facts.papers),
        sample_size=sample_size,
        question=_payload(str(bad_out.get("question") or bad.sample_id)),
        paper_title=_payload(str(bad_out.get("paper_title") or "the paper")),
        naive_answer=_payload(str(bad_out.get("raw") or "")),
        cited_payload=cited_payload,
        gated_question=_payload(str(_output(gated).get("question") or gated.sample_id)),
        answered_question=_payload(str(cited_out.get("question") or cited.sample_id)),
        answered_payload=cited_payload,
        tau=f"{facts.tau:.2f}".rstrip("0").rstrip(".") if facts.tau else "0",
        tau_strict=(f"{facts.tau_strict:.2f}".rstrip("0").rstrip(".") if facts.tau_strict else "0"),
        naive_correct=_m(results, "naive_rag", "answer_correctness"),
        hybrid_correct=_m(results, "hybrid_rerank", "answer_correctness"),
        cited_citations=_m(results, "cited_answers", "citation_accuracy"),
        guarded_abstention=_m(results, "guarded", "abstention_accuracy"),
        answered_unanswerable=_rate(results, "naive_rag", "answered_unanswerable"),
        evidence_in_context=_rate(results, "hybrid_rerank", "evidence_in_context"),
        gated_rate=_rate(results, "guarded", "gated"),
        invalid_citation=_rate(results, "guarded", "invalid_citation"),
        abstained_answerable=_rate(results, "guarded", "abstained_answerable"),
        strict_answered_unanswerable=_rate(results, "strict_gate", "answered_unanswerable"),
        strict_abstained_answerable=_rate(results, "strict_gate", "abstained_answerable"),
        failure_retrieval=_rate(results, "guarded", "failure_retrieval"),
        failure_generation=_rate(results, "guarded", "failure_generation"),
    )


def build_lesson(results: LessonResults) -> Lesson:
    f = _scene_facts(results)
    n = f.sample_size
    papers = f.papers

    m = _m
    r = _rate

    # Claim-aware wording helpers.
    c1 = CLAIMS[0].holds(results)
    c2 = CLAIMS[1].holds(results)
    c3 = CLAIMS[2].holds(results)
    c4 = CLAIMS[3].holds(results)
    c5 = CLAIMS[4].holds(results)
    c6 = CLAIMS[5].holds(results)

    step2_rate = (
        f"answers **{r(results, 'naive_rag', 'answered_unanswerable')}** of them anyway"
        if c1
        else (
            f"answers {r(results, 'naive_rag', 'answered_unanswerable')} of them"
            " (not a clear majority on this sample)"
        )
    )
    step3_move = (
        f"Answer correctness moves from {m(results, 'naive_rag', 'answer_correctness')} to"
        f" **{m(results, 'hybrid_rerank', 'answer_correctness')}**"
        if c2
        else (
            "Answer correctness"
            f" {la.differs(results, 'answer_correctness', 'naive_rag', 'hybrid_rerank')}"
        )
    )
    step5_abstention = (
        f"Abstention accuracy reaches **{m(results, 'guarded', 'abstention_accuracy')}**"
        f" (structured answers alone: {m(results, 'cited_answers', 'abstention_accuracy')})"
        if c3
        else (
            "Abstention accuracy"
            f" {la.differs(results, 'abstention_accuracy', 'cited_answers', 'guarded')}"
        )
    )
    invalid_line = (
        "and no returned answer has an invalid citation"
        if c5
        else "and citation ids are checked before any answer is returned"
    )
    step6_unans = (
        f"Answers to unanswerable questions move from"
        f" {r(results, 'guarded', 'answered_unanswerable')} to"
        f" **{r(results, 'strict_gate', 'answered_unanswerable')}**."
        if c4
        else (
            "Answers to unanswerable questions"
            f" {r(results, 'guarded', 'answered_unanswerable')} versus"
            f" {r(results, 'strict_gate', 'answered_unanswerable')}."
        )
    )
    step8_abstention = (
        f"raised abstention accuracy from {m(results, 'naive_rag', 'abstention_accuracy')} to"
        f" **{m(results, 'guarded', 'abstention_accuracy')}**"
        if c6
        else (
            "changed abstention accuracy"
            f" ({la.differs(results, 'abstention_accuracy', 'naive_rag', 'guarded')})"
        )
    )

    return Lesson.model_validate(
        {
            "schema_version": 1,
            "id": LESSON_ID,
            "title": TITLE,
            "summary": SUMMARY,
            "level": "advanced",
            "minutes": 15,
            "layout": {"cols": 7, "rows": 4},
            "metrics": results.metrics,
            "goals": [
                {
                    "text": "Why a naive RAG answers questions the document cannot answer",
                    "step": "confidently-wrong",
                },
                {
                    "text": "Structured answers with citations you can check",
                    "step": "citations",
                },
                {
                    "text": "Abstention guardrails before and after the model",
                    "step": "guardrails",
                },
                {
                    "text": "Coverage vs abstention: choosing a threshold",
                    "step": "strict-gate",
                },
                {
                    "text": "Using evals and traces to find which stage failed",
                    "step": "evals-traces",
                },
            ],
            "steps": [
                step(
                    "naive",
                    short="Naive RAG",
                    chapter="problem",
                    title="The quickest paper Q&A prototype",
                    body=[
                        (
                            "A reader opens an NLP paper and asks questions about it. The prototype"
                            " extracts the PDF text layer, cuts it into 400-token windows, embeds"
                            " them, and sends the 5 closest windows to DeepSeek V4.1 Flash with the"
                            " question."
                        ),
                        (
                            f"Across {n} questions about {papers} papers, half of which the paper"
                            " actually answers, answer correctness on the answerable half is"
                            f" **{m(results, 'naive_rag', 'answer_correctness')}**. Median latency"
                            f" is {m(results, 'naive_rag', 'latency_p50_ms')} at"
                            f" {m(results, 'naive_rag', 'cost_per_1k_usd')} per 1,000 requests."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Questions come from Qasper: NLP practitioners read only a paper's title"
                        " and abstract, asked what they wanted to know, and other experts answered"
                        " from the full paper or marked the question unanswerable.",
                    ),
                    changes=[
                        added("pypdf text layer"),
                        added("Fixed 400-token windows"),
                        added("Vector top-5 per paper"),
                        added("Free-text answer"),
                    ],
                    code=code("python", NAIVE_CODE, caption="The whole prototype"),
                    scene=scenes.naive(f),
                    **la.step_fields(results, "naive_rag"),
                ),
                step(
                    "confidently-wrong",
                    short="Confidently wrong",
                    chapter="problem",
                    title="It answers questions the paper cannot answer",
                    body=[
                        (
                            "Half the questions have no answer in the paper; experts checked. Real"
                            " users ask fewer of these, so the even split overstates how often it"
                            " happens, but it makes the failure easy to measure. The prototype"
                            f" {step2_rate}, and abstention accuracy is"
                            f" {m(results, 'naive_rag', 'abstention_accuracy')}."
                        ),
                        (
                            f'Example: *"{f.question}"* about *{f.paper_title}* gets'
                            f' *"{f.naive_answer}"*. There is no citation to check, and nothing in'
                            " the response tells the reader it was guessed."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "Retrieval always returns 5 chunks, even when none is relevant. A model"
                        " handed 5 plausible chunks tends to produce a plausible answer.",
                    ),
                    changes=[updated("Same run, unanswerable questions inspected")],
                    scene=scenes.confidently_wrong(f),
                    **la.step_fields(results, "naive_rag"),
                ),
                step(
                    "retrieval",
                    short="Better retrieval",
                    chapter="technique",
                    title="Section chunks, hybrid search and rerank",
                    body=[
                        (
                            "Rebuild the front of the pipeline with what the earlier lessons"
                            " measured: Docling turns each PDF into sections, chunks follow"
                            " headings and carry their heading path, BM25 and vectors are fused"
                            " with RRF, and a cross-encoder reranks 30 candidates down to 5."
                        ),
                        (
                            f"{step3_move}; the human-marked evidence is in the 5 chunks for"
                            f" {r(results, 'hybrid_rerank', 'evidence_in_context')} of answerable"
                            " questions (naive:"
                            f" {r(results, 'naive_rag', 'evidence_in_context')}). Latency is"
                            f" {m(results, 'hybrid_rerank', 'latency_p50_ms')}. Unanswerable"
                            " questions still get answers:"
                            f" {r(results, 'hybrid_rerank', 'answered_unanswerable')}."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Better retrieval makes answers better when an answer exists. It does"
                        " nothing about questions without one; that needs a decision, not a"
                        " search.",
                    ),
                    changes=[
                        updated("Docling sections, ≤ 450 tokens"),
                        added("BM25 + vector, RRF"),
                        added("Rerank 30 → 5"),
                    ],
                    scene=scenes.retrieval(f),
                    **la.step_fields(results, "hybrid_rerank"),
                ),
                step(
                    "citations",
                    short="Citations",
                    chapter="technique",
                    title="Structured answers that cite their sources",
                    body=[
                        (
                            "Label the 5 chunks C1 to C5 and require a JSON answer: `answerable`,"
                            " `answer`, `citations`. The model may now say the excerpts do not"
                            " answer the question, and every answer points at the chunks it used."
                        ),
                        (
                            "Citation accuracy (at least one cited chunk contains the human-marked"
                            " evidence, and no invented ids) is"
                            f" **{m(results, 'cited_answers', 'citation_accuracy')}**. With an"
                            " explicit way out, abstention accuracy moves from"
                            f" {m(results, 'hybrid_rerank', 'abstention_accuracy')} to"
                            f" {m(results, 'cited_answers', 'abstention_accuracy')}."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "A citation is only useful if your code can check it. Ask for ids of"
                        " excerpts you sent, not page numbers or titles the model has to"
                        " remember.",
                    ),
                    changes=[
                        added("JSON schema answer"),
                        added("Citations C1-C5"),
                        added("`answerable` flag"),
                    ],
                    code=code("python", CITED_CODE, caption="The answer contract"),
                    scene=scenes.citations(f),
                    **la.step_fields(results, "cited_answers"),
                ),
                step(
                    "guardrails",
                    short="Guardrails",
                    chapter="technique",
                    title="Abstain before and after the model",
                    body=[
                        (
                            "Two checks around the model. Before: if the reranker's best score is"
                            f" below τ = {f.tau}, tuned on Qasper's validation split and never on"
                            " these questions, abstain without calling the model. After: every"
                            " citation must be one of C1-C5 and share content with the answer; on"
                            " failure the model gets one retry with the error, then the service"
                            " abstains."
                        ),
                        (
                            f"The gate skips the model on {r(results, 'guarded', 'gated')} of"
                            f" requests. {step5_abstention}, answers to unanswerable questions drop"
                            f" to {r(results, 'guarded', 'answered_unanswerable')}, {invalid_line}."
                            " Calls per request:"
                            f" {m(results, 'guarded', 'llm_calls_per_request')}."
                        ),
                    ],
                    callout=callout(
                        "warning",
                        "A guardrail that only says no is easy. Track what it refuses on questions"
                        " you can answer: here"
                        f" {r(results, 'guarded', 'abstained_answerable')} of answerable"
                        " questions.",
                    ),
                    changes=[
                        added("Gate: rerank score below τ"),
                        added("Citation validator, 1 retry"),
                        updated(
                            "Correctness"
                            f" {m(results, 'cited_answers', 'answer_correctness')} →"
                            f" {m(results, 'guarded', 'answer_correctness')}"
                        ),
                    ],
                    code=code("python", GUARD_CODE, caption="Gate and validator"),
                    in_production=[
                        (
                            "In production document Q&A, we tuned the abstention threshold on a"
                            " labelled eval set with real unanswerable questions, and we re-tuned"
                            " it every time the reranker or chunking changed. A threshold copied"
                            " from another index is a guess."
                        ),
                        (
                            "Citations were validated in code before any answer reached a user: ids"
                            " had to exist, and the cited passage had to support the claim. A"
                            " failed check meant one retry, then an honest 'I could not find this"
                            " in the document'."
                        ),
                    ],
                    scene=scenes.guardrails(f),
                    **la.step_fields(results, "guarded"),
                ),
                step(
                    "strict-gate",
                    short="Stricter gate",
                    chapter="tradeoff",
                    title="How much coverage will you trade for fewer wrong answers?",
                    body=[
                        (
                            f"Raise the gate to τ = {f.tau_strict}, the lowest threshold that"
                            " refused 90% of unanswerable questions on the validation split."
                            f" {step6_unans}"
                        ),
                        (
                            "The cost is coverage: refused answerable questions go from"
                            f" {r(results, 'guarded', 'abstained_answerable')} to"
                            f" **{r(results, 'strict_gate', 'abstained_answerable')}**, and answer"
                            " correctness from"
                            f" {m(results, 'guarded', 'answer_correctness')} to"
                            f" {m(results, 'strict_gate', 'answer_correctness')}. Cost per 1,000"
                            " requests falls to"
                            f" {m(results, 'strict_gate', 'cost_per_1k_usd')} because more"
                            " requests never reach the model."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "There is no correct threshold, only a correct owner. Product decides"
                        " whether a wrong answer or a refusal is worse, and the eval set shows"
                        " what each choice costs.",
                    ),
                    changes=[updated(f"Gate τ {f.tau} → {f.tau_strict}")],
                    scene=scenes.strict_gate(f),
                    **la.step_fields(results, "strict_gate"),
                ),
                step(
                    "evals-traces",
                    short="Evals & traces",
                    chapter="technique",
                    title="Find which stage failed",
                    body=[
                        (
                            "Every request is traced in Langfuse with spans for retrieve, rerank,"
                            " gate, generate and validate, and every run is scored against the"
                            " Qasper labels: a judge model from another family grades answers, and"
                            " code grades citations and abstentions."
                        ),
                        (
                            "Of the guarded pipeline's failures on answerable questions,"
                            f" **{r(results, 'guarded', 'failure_retrieval')}** had no evidence in"
                            " the 5 chunks (a retrieval problem) and"
                            f" {r(results, 'guarded', 'failure_generation')} had the evidence but"
                            " still answered badly or refused (a generation or threshold problem)."
                            " Those two numbers say where the next week of work should go."
                        ),
                    ],
                    callout=callout(
                        "tip",
                        "Keep the per-stage view. An overall accuracy number tells you something is"
                        " wrong; a trace with retrieval and generation scored separately tells you"
                        " what.",
                    ),
                    changes=[
                        added("Trace per request, span per stage"),
                        added("Judge + code-graded evals"),
                        added("Failure attribution"),
                    ],
                    code=code("python", FAILURE_CODE, caption="Attribute each failure to a stage"),
                    in_production=[
                        (
                            "Traces were the cheapest debugging tool we had. Logging retrieved ids,"
                            " rerank scores and the gate decision per request let us replay any bad"
                            " answer and see whether search or the model was at fault."
                        ),
                    ],
                    scene=scenes.evals_traces(f),
                    **la.step_fields(results, "guarded"),
                ),
                step(
                    "recap",
                    short="Recap",
                    chapter="recap",
                    title="Recap: from prototype to an assistant you can trust",
                    body=[
                        (
                            "Section-aware ingestion, hybrid search and rerank raised answer"
                            " correctness from"
                            f" {m(results, 'naive_rag', 'answer_correctness')} to"
                            f" {m(results, 'hybrid_rerank', 'answer_correctness')}. Structured"
                            f" citations, a confidence gate and a citation validator"
                            f" {step8_abstention}, with"
                            f" {m(results, 'guarded', 'citation_accuracy')} citation accuracy"
                            + (" and no invalid citations." if c5 else ".")
                        ),
                        (
                            "The final pipeline answers in"
                            f" {m(results, 'guarded', 'latency_p50_ms')} (median) for"
                            f" {m(results, 'guarded', 'cost_per_1k_usd')} per 1,000 requests. The"
                            " threshold is a product decision, and evals plus traces show where the"
                            " remaining failures come from."
                        ),
                    ],
                    callout=callout(
                        "insight",
                        "Every component here earned its place with a measurement. Keep the eval"
                        " set, and re-run it before changing any stage.",
                    ),
                    scene=scenes.recap(f),
                    **la.step_fields(results, "guarded"),
                ),
            ],
            "provenance": results.provenance,
        }
    )


CLAIMS = [
    Claim(
        "The naive pipeline answers most unanswerable questions",
        lambda r: _diag_mean(r, "naive_rag", "answered_unanswerable") > 0.5,
    ),
    Claim(
        "Better retrieval raises answer correctness",
        lambda r: (
            _metric(r, "hybrid_rerank", "answer_correctness")
            > _metric(r, "naive_rag", "answer_correctness")
        ),
    ),
    Claim(
        "Guardrails raise abstention accuracy over structured answers alone",
        lambda r: (
            _metric(r, "guarded", "abstention_accuracy")
            > _metric(r, "cited_answers", "abstention_accuracy")
        ),
    ),
    Claim(
        "A stricter gate refuses more unanswerable questions and more answerable ones",
        lambda r: (
            _diag_mean(r, "strict_gate", "answered_unanswerable")
            <= _diag_mean(r, "guarded", "answered_unanswerable")
            and _diag_mean(r, "strict_gate", "abstained_answerable")
            > _diag_mean(r, "guarded", "abstained_answerable")
        ),
    ),
    Claim(
        "Every answer the guarded pipeline returns has valid citation ids",
        lambda r: _diag_mean(r, "guarded", "invalid_citation") == 0.0,
    ),
    Claim(
        "From naive to guarded, abstention accuracy goes up",
        lambda r: (
            _metric(r, "guarded", "abstention_accuracy")
            > _metric(r, "naive_rag", "abstention_accuracy")
        ),
    ),
]

NOTES = (
    "50/50 answerable/unanswerable split overstates real prevalence; arXiv v1 PDFs with Qasper"
    f" full_text fallback when section coverage < 85%; Ragas {RAGAS_VERSION}"
    " FactualCorrectness(mode=f1); costs at OpenCode Go list prices.",
)
