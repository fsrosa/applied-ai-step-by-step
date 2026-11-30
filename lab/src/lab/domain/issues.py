"""Lab issues raised by export, publish and doctor (spec §6.4)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

RUN_MISSING = "run_missing"  # E1
RUN_STALE = "run_stale"  # E2 (warning)
MIXED_COMMITS = "mixed_commits"  # E3
DIRTY_RUN = "dirty_run"  # E4 (warning: forces placeholder)
RUN_UNHEALTHY = "run_unhealthy"  # E5
CLAIM_FAILED = "claim_failed"  # E6
NUMBER_NOT_MEASURED = "number_not_measured"  # E7
PROVENANCE_ALTERED = "provenance_altered"  # E8
CONTRACT_INVALID = "contract_invalid"  # E9
PRICING_MISSING = "pricing_missing"  # E10
MODEL_MISMATCH = "model_mismatch"  # E11
GATEWAY_CACHE_HIT = "gateway_cache_hit"  # E12
ENRICHMENT_MISSING = "enrichment_missing"  # E13
CONTRACT_WARNING = "contract_warning"
UNKNOWN_LESSON = "unknown_lesson"
PLACEHOLDER_LESSON = "placeholder_lesson"
LESSON_FILE_MISSING = "lesson_file_missing"


@dataclass(frozen=True)
class LabIssue:
    code: str
    message: str
    variant: str | None = None
    blocking: bool = True

    def render(self) -> str:
        level = "" if self.blocking else "warning: "
        where = f" [{self.variant}]" if self.variant else ""
        return f"{level}{self.code}{where}: {self.message}"


def blocking(issues: Iterable[LabIssue]) -> list[LabIssue]:
    return [i for i in issues if i.blocking]


def warnings(issues: Iterable[LabIssue]) -> list[LabIssue]:
    return [i for i in issues if not i.blocking]
