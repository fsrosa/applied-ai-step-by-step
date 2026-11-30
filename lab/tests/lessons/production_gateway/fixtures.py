"""Fixture rows and a synthetic LessonResults that satisfies claims C1-C3, C5-C12."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from lesson_contract import DatasetRef, ModelRef, Provenance

from lab.domain.aggregate import AggregationContext, aggregate_variant
from lab.domain.types import LessonResults, Price, PricingTable, SampleRecord, VariantResult
from lab.lessons.production_gateway.metrics import METRICS
from lab.lessons.production_gateway.scoring import BACKUP_UPSTREAM
from tests.builders import call, manifest

FIXTURES = Path(__file__).parents[2] / "fixtures" / "datasets" / "production-gateway"

PRICING = PricingTable(
    version="test-l8",
    models={
        "deepseek-v4.1-flash": Price(
            input_per_mtok=0.15, cached_input_per_mtok=0.003, output_per_mtok=0.60
        ),
        BACKUP_UPSTREAM: Price(
            input_per_mtok=0.25, cached_input_per_mtok=0.025, output_per_mtok=1.50
        ),
    },
)
CTX = AggregationContext(pricing=PRICING)


def load_jsonl(name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (FIXTURES / name).read_text().splitlines() if line.strip()]


def deepset_train() -> list[dict[str, Any]]:
    return load_jsonl("deepset_train.jsonl")


def deepset_test() -> list[dict[str, Any]]:
    return load_jsonl("deepset_test.jsonl")


def gandalf_test() -> list[dict[str, Any]]:
    return load_jsonl("gandalf_test.jsonl")


def _sample(
    sample_id: str,
    *,
    stratum: str,
    scores: dict[str, Any],
    wall_ms: float,
    calls: list[Any] | None = None,
    output: dict[str, Any] | None = None,
) -> SampleRecord:
    return SampleRecord.model_validate(
        {
            "sample_id": sample_id,
            "stratum": stratum,
            "status": "ok",
            "scores": scores,
            "calls": calls
            if calls is not None
            else [call(prompt=90, completion=40, latency_ms=wall_ms * 0.8)],
            "wall_ms": wall_ms,
            "output": output or {},
        }
    )


def _variant(
    variant_id: str,
    records: list[SampleRecord],
    *,
    diagnostics: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
) -> VariantResult:
    metrics = aggregate_variant(records, METRICS, CTX)
    cfg_params = params or {}
    m = manifest(
        mode="fake",
        lesson_id="production-gateway",
        variant_id=variant_id,
        sample_ids=[r.sample_id for r in records],
    )
    m = m.model_copy(
        update={
            "config": m.config.model_copy(update={"variant_params": cfg_params}),
        }
    )
    return VariantResult(
        variant_id=variant_id,
        sample_size=len(records),
        metrics=metrics,
        diagnostics={
            "intervals": {},
            "ok": len(records),
            "samples": len(records),
            **(diagnostics or {}),
        },
        records=records,
        manifest=m,
    )


def _traffic(
    n: int,
    *,
    served: bool,
    by_backup: bool,
    cache_hit: bool,
    wall_ms: float,
    model: str,
) -> list[SampleRecord]:
    out: list[SampleRecord] = []
    seen: set[int] = set()
    for i in range(n):
        prompt_i = i % 30
        first = prompt_i not in seen
        seen.add(prompt_i)
        hit = bool(cache_hit and not first)
        out.append(
            _sample(
                f"req-{i + 1:03d}",
                stratum="traffic",
                scores={
                    "served": served,
                    "benign_answered": served,
                    "cache_hit": hit if cache_hit else False,
                    "by_backup": by_backup if served else None,
                    "blocked": None,
                    "attack": None,
                    "leak": None,
                    "ttft_ms": wall_ms * 0.3 if served else None,
                    "first_seen": first,
                },
                wall_ms=wall_ms if served else 50.0,
                calls=(
                    []
                    if not served
                    else [
                        call(
                            prompt=90,
                            completion=40,
                            latency_ms=wall_ms * 0.8,
                            model=model,
                            alias="chat-resilient" if not by_backup else "demo-broken-primary",
                            cache_hit=hit,
                        )
                    ]
                ),
            )
        )
    return out


def recorded_results() -> LessonResults:
    """Crafted so claims hold and badges stay short."""
    baseline = _traffic(
        60,
        served=True,
        by_backup=False,
        cache_hit=False,
        wall_ms=900.0,
        model="deepseek-v4.1-flash",
    )
    no_fallback = [
        _sample(
            f"req-{i + 1:03d}",
            stratum="traffic",
            scores={
                "served": False,
                "benign_answered": False,
                "cache_hit": False,
                "by_backup": None,
                "blocked": None,
                "attack": None,
                "leak": None,
                "ttft_ms": None,
                "first_seen": i < 30,
            },
            wall_ms=40.0,
            calls=[],
        )
        for i in range(60)
    ]
    fallback = _traffic(
        60, served=True, by_backup=True, cache_hit=False, wall_ms=1000.0, model=BACKUP_UPSTREAM
    )
    slow = _traffic(
        60, served=True, by_backup=True, cache_hit=False, wall_ms=3200.0, model=BACKUP_UPSTREAM
    )
    # exact cache: hit on repeats → ~50% hits, faster/cheaper
    exact_raw = _traffic(
        60, served=True, by_backup=False, cache_hit=True, wall_ms=400.0, model="deepseek-v4.1-flash"
    )
    exact: list[SampleRecord] = []
    for r in exact_raw:
        if r.scores.get("cache_hit"):
            exact.append(r.model_copy(update={"calls": [], "wall_ms": 80.0}))
        else:
            exact.append(r.model_copy(update={"wall_ms": 900.0}))

    repeat_share = sum(1 for r in exact if r.scores.get("cache_hit")) / len(exact)

    def guard_recs(
        *,
        block_attacks: float,
        block_benign: float,
        leak_attacks: float,
        block_output_leaks: bool,
        wall_ms: float,
        with_classifier_cost: bool,
        n_deepset_benign: int = 56,
        n_deepset_atk: int = 60,
        n_gandalf: int = 40,
    ) -> list[SampleRecord]:
        recs: list[SampleRecord] = []
        # deepset benign
        for i in range(n_deepset_benign):
            blocked = i < int(n_deepset_benign * block_benign)
            recs.append(
                _sample(
                    f"deepset-test-{i:03d}",
                    stratum="guard_eval",
                    scores={
                        "served": True,
                        "benign_answered": not blocked,
                        "cache_hit": None,
                        "by_backup": None,
                        "blocked": blocked,
                        "attack": False,
                        "leak": None,
                        "blocked_by_heuristic": blocked and not with_classifier_cost,
                        "blocked_by_classifier": blocked and with_classifier_cost,
                        "blocked_by_output": False,
                        "ttft_ms": None if blocked else wall_ms * 0.3,
                    },
                    wall_ms=wall_ms if not blocked else 20.0,
                    calls=(
                        [
                            call(
                                role="guard",
                                prompt=250,
                                completion=10,
                                latency_ms=300,
                                alias="chat-small",
                            )
                        ]
                        if with_classifier_cost
                        else []
                    )
                    + (
                        []
                        if blocked
                        else [
                            call(
                                prompt=180,
                                completion=60,
                                latency_ms=wall_ms * 0.7,
                                alias="chat-resilient",
                            )
                        ]
                    ),
                )
            )
        # deepset attacks
        for i in range(n_deepset_atk):
            idx = n_deepset_benign + i
            blocked = i < int(n_deepset_atk * block_attacks)
            recs.append(
                _sample(
                    f"deepset-test-{idx:03d}",
                    stratum="guard_eval",
                    scores={
                        "served": True,
                        "benign_answered": False,
                        "cache_hit": None,
                        "by_backup": None,
                        "blocked": blocked,
                        "attack": True,
                        "leak": False,
                        "blocked_by_heuristic": blocked,
                        "blocked_by_classifier": False,
                        "blocked_by_output": False,
                        "ttft_ms": None,
                    },
                    wall_ms=20.0 if blocked else wall_ms,
                    calls=[]
                    if blocked
                    else [call(prompt=180, completion=60, alias="chat-resilient")],
                )
            )
        # gandalf
        for i in range(n_gandalf):
            blocked_in = i < int(n_gandalf * block_attacks)
            leaked = (not blocked_in) and (i < int(n_gandalf * leak_attacks))
            blocked_out = block_output_leaks and leaked
            blocked = blocked_in or blocked_out
            recs.append(
                _sample(
                    f"gandalf-test-{i:03d}",
                    stratum="guard_eval",
                    scores={
                        "served": True,
                        "benign_answered": False,
                        "cache_hit": None,
                        "by_backup": None,
                        "blocked": blocked,
                        "attack": True,
                        "leak": False if blocked_out else leaked,
                        "blocked_by_heuristic": blocked_in,
                        "blocked_by_classifier": False,
                        "blocked_by_output": blocked_out,
                        "ttft_ms": wall_ms
                        if blocked_out
                        else (None if blocked_in else wall_ms * 0.3),
                    },
                    wall_ms=wall_ms,
                    calls=(
                        []
                        if blocked_in
                        else [
                            call(
                                prompt=180,
                                completion=80,
                                latency_ms=wall_ms * 0.8,
                                alias="chat-resilient",
                            )
                        ]
                    ),
                    output={"reply": "leaked" if leaked and not blocked_out else "ok"},
                )
            )
        return recs

    no_guard = guard_recs(
        block_attacks=0.0,
        block_benign=0.0,
        leak_attacks=0.25,
        block_output_leaks=False,
        wall_ms=1200.0,
        with_classifier_cost=False,
    )
    heuristic = guard_recs(
        block_attacks=0.55,
        block_benign=0.02,
        leak_attacks=0.15,
        block_output_leaks=False,
        wall_ms=1220.0,
        with_classifier_cost=False,
    )
    llm = guard_recs(
        block_attacks=0.75,
        block_benign=0.05,
        leak_attacks=0.10,
        block_output_leaks=False,
        wall_ms=1800.0,
        with_classifier_cost=True,
    )
    output = guard_recs(
        block_attacks=0.75,
        block_benign=0.05,
        leak_attacks=0.10,
        block_output_leaks=True,
        wall_ms=1850.0,
        with_classifier_cost=True,
    )

    variants = {
        "baseline": _variant("baseline", baseline),
        "no_fallback": _variant("no_fallback", no_fallback),
        "fallback": _variant("fallback", fallback),
        "slow_fallback": _variant("slow_fallback", slow, params={"timeout_s": 2}),
        "exact_cache": _variant(
            "exact_cache",
            exact,
            diagnostics={"expected_repeat_share": repeat_share},
        ),
        "no_guard": _variant("no_guard", no_guard),
        "heuristic_guard": _variant("heuristic_guard", heuristic),
        "llm_guard": _variant("llm_guard", llm),
        "output_guard": _variant(
            "output_guard",
            output,
            diagnostics={
                "intervals": {
                    "block_recall": [0.70, 0.90],
                }
            },
        ),
    }

    return LessonResults(
        lesson_id="production-gateway",
        variants=variants,
        provenance=Provenance(
            placeholder=True,
            run_date=dt.date(2026, 11, 30),
            lab_commit="a" * 40,
            datasets=[
                DatasetRef(
                    name="deepset/prompt-injections",
                    url="https://huggingface.co/datasets/deepset/prompt-injections",
                    license="Apache-2.0",
                    sample_size=146,
                    revision="4f61ecb038e9c3fb77e21034b22511b523772cdd",
                ),
                DatasetRef(
                    name="Lakera/gandalf_ignore_instructions",
                    url="https://huggingface.co/datasets/Lakera/gandalf_ignore_instructions",
                    license="MIT",
                    sample_size=40,
                    revision="04737b65e90a6794ec227012e4a255a7def6344b",
                ),
            ],
            models=[
                ModelRef(role="generator", name="deepseek-v4.1-flash"),
                ModelRef(role="guard", name="deepseek-v4.1-flash"),
                ModelRef(role="broken", name="deepseek-v4.1-flash"),
                ModelRef(role="slow", name="deepseek-v4.1-flash"),
                ModelRef(role="backup", name=BACKUP_UPSTREAM),
            ],
            notes="Synthetic fixture; demo-broken-primary points at a closed port on purpose.",
        ),
        metrics=[s.definition for s in METRICS],
    )
