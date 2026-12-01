"""Post-run Langfuse read-back (EXT-16)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from lab.adapters.langfuse_reader import FakeTraceReader
from lab.domain.types import JSON, SampleRecord
from lab.lesson_api import Enrichment, Scores
from lab.lessons.observability_langfuse.trace_shape import enrichment_scores, summarize_trace
from lab.ports import TraceReader

VARIANT_IDS = frozenset(
    {
        "v2_gateway_only",
        "v2_traced",
        "v2_managed",
        "v1_managed",
        "v1_sampled_25",
    }
)
ROLES = ("classifier", "drafter")


async def enrich(reader: TraceReader, records: Sequence[SampleRecord]) -> Mapping[str, Scores]:
    out: dict[str, Scores] = {}
    for record in records:
        if record.status != "ok":
            continue
        lab_calls = float(sum(1 for c in record.calls if c.kind == "chat" and c.role in ROLES))
        if not record.trace_id:
            # Gateway-only / mode off: no app trace id — look for nothing; treat as incomplete.
            summary = summarize_trace([], traced=False)
            scores = enrichment_scores(summary)
            scores["lab_llm_calls"] = lab_calls
            scores["trace_complete"] = False
            out[record.sample_id] = scores
            continue
        observations: list[JSON] = list(await reader.observations(record.trace_id))
        if isinstance(reader, FakeTraceReader) and record.traced:
            # The no-op tracer emits no spans offline; the record's stage timings stand in.
            observations += [
                {"type": "SPAN", "name": name, "latency": durations[-1] / 1000}
                for name, durations in record.stages.items()
                if durations
            ]
        summary = summarize_trace(observations, traced=record.traced)
        scores = enrichment_scores(summary)
        scores["lab_llm_calls"] = lab_calls
        out[record.sample_id] = scores
    return out


ENRICHMENT = Enrichment(version="1", variants=VARIANT_IDS, run=enrich)
