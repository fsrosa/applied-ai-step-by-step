"""Validation issue type and the stable issue codes used by rules, check and CI output."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

# Lesson rules
DUPLICATE_STEP_ID = "duplicate_step_id"  # L1
DUPLICATE_METRIC_ID = "duplicate_metric_id"  # L2
GOAL_UNKNOWN_STEP = "goal_unknown_step"  # L3
METRIC_VALUES_MISMATCH = "metric_values_mismatch"  # L4
CHAPTER_ORDER = "chapter_order"  # L5
DUPLICATE_SCENE_ID = "duplicate_scene_id"  # L6
LINK_UNKNOWN_ENTITY = "link_unknown_entity"  # L7
LINK_SELF_LOOP = "link_self_loop"  # L7
DUPLICATE_LINK_PAIR = "duplicate_link_pair"  # L8
FLOW_UNKNOWN_ENTITY = "flow_unknown_entity"  # L9
FLOW_NO_LINK = "flow_no_link"  # L9
ENTITY_OUT_OF_BOUNDS = "entity_out_of_bounds"  # L10
ENTITY_CELL_COLLISION = "entity_cell_collision"  # L10
GROUP_UNKNOWN_MEMBER = "group_unknown_member"  # L11
GROUP_OVERLAP = "group_overlap"  # L11
RAW_HTML = "raw_html"  # L14
MISSING_IN_PRODUCTION = "missing_in_production"  # L15
ENTITY_KIND_CHANGED = "entity_kind_changed"  # L16
METRIC_VALUE_INVALID = "metric_value_invalid"  # L17
METRIC_UNIT_INVALID = "metric_unit_invalid"  # L17
RUN_DATE_IN_FUTURE = "run_date_in_future"  # L19
TRACE_URL_SCHEME = "trace_url_scheme"  # L20
CODE_TOO_LONG = "code_too_long"  # L21
MEASUREMENT_MISSING = "measurement_missing"  # L22
LINK_CROSSES_ENTITY = "link_crosses_entity"  # W1 (warning)

# Catalog and cross-file rules
DUPLICATE_CATALOG_ID = "duplicate_catalog_id"  # C1
READY_LESSON_INVALID = "ready_lesson_invalid"  # C2
CATALOG_TITLE_MISMATCH = "catalog_title_mismatch"  # C3
ORPHAN_LESSON_FILE = "orphan_lesson_file"  # C4
LESSON_ID_FILENAME_MISMATCH = "lesson_id_filename_mismatch"  # X3
NOT_CANONICAL = "not_canonical"  # X4

# Generated artifacts
SCHEMA_STALE = "schema_stale"  # G1

# Parsing (raised by check/fmt when a file cannot be turned into a model)
INVALID_JSON = "invalid_json"
INVALID_SHAPE = "invalid_shape"
CATALOG_MISSING = "catalog_missing"


type Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class Issue:
    code: str
    path: str
    message: str
    file: str = ""
    severity: Severity = "error"

    @property
    def is_error(self) -> bool:
        return self.severity == "error"

    def in_file(self, file: str) -> Issue:
        return replace(self, file=file)

    def render(self) -> str:
        where = f"{self.file}: " if self.file else ""
        level = "warning: " if self.severity == "warning" else ""
        at = f" at {self.path}" if self.path else ""
        return f"{where}{level}{self.code}{at}: {self.message}"


def errors(issues: Iterable[Issue]) -> list[Issue]:
    return [issue for issue in issues if issue.is_error]


def warnings(issues: Iterable[Issue]) -> list[Issue]:
    return [issue for issue in issues if not issue.is_error]


class ContractViolation(ValueError):
    """Raised by model validators; carries every error found, not just the first."""

    def __init__(self, issues: list[Issue]) -> None:
        self.issues = issues
        lines = "\n".join(f"  - {issue.render()}" for issue in issues)
        super().__init__(f"{len(issues)} contract issue(s):\n{lines}")
