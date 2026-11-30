"""Pure validation rules (spec §3). Derivers never raise and never do I/O."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction

from pydantic import BaseModel

from lesson_contract import issues as codes
from lesson_contract.issues import Issue
from lesson_contract.markdown import parse_inline
from lesson_contract.models import Catalog, Lesson, Scene, Step

MAX_CODE_LINES = 40
_RAW_HTML = re.compile(r"<[A-Za-z/!]")
_UNITLESS_FORMATS = frozenset({"percent", "duration_ms", "usd"})


def canonical_json(model: BaseModel) -> str:
    return model.model_dump_json(indent=2) + "\n"


def is_canonical(text: str, model: BaseModel) -> bool:
    return text == canonical_json(model)


# --- Lesson rules -------------------------------------------------------------------------


def lesson_issues(lesson: Lesson, today: dt.date) -> list[Issue]:
    found: list[Issue] = []
    found += _duplicate_ids(
        (s.id for s in lesson.steps), "steps", codes.DUPLICATE_STEP_ID, "step id"
    )
    found += _duplicate_ids(
        (m.id for m in lesson.metrics), "metrics", codes.DUPLICATE_METRIC_ID, "metric id"
    )
    found += _goal_issues(lesson)
    found += _metric_value_issues(lesson)
    found += _chapter_order_issues(lesson.steps)
    for i, step in enumerate(lesson.steps):
        found += _scene_issues(
            step.scene, lesson.layout.cols, lesson.layout.rows, f"steps[{i}].scene"
        )
    found += _raw_html_issues(lesson)
    found += _in_production_issues(lesson.steps)
    found += _entity_kind_issues(lesson.steps)
    found += _metric_unit_issues(lesson)
    found += _run_date_issues(lesson, today)
    found += _url_scheme_issues(lesson)
    found += _code_length_issues(lesson.steps)
    found += _measurement_issues(lesson.steps)
    return found


def _duplicate_ids(ids: Iterable[str], path: str, code: str, what: str) -> list[Issue]:
    seen: set[str] = set()
    found: list[Issue] = []
    for i, id_ in enumerate(ids):
        if id_ in seen:
            found.append(Issue(code, f"{path}[{i}].id", f"{what} '{id_}' is used more than once"))
        seen.add(id_)
    return found


def _goal_issues(lesson: Lesson) -> list[Issue]:
    step_ids = {s.id for s in lesson.steps}
    return [
        Issue(
            codes.GOAL_UNKNOWN_STEP, f"goals[{i}].step", f"goal points at unknown step '{g.step}'"
        )
        for i, g in enumerate(lesson.goals)
        if g.step not in step_ids
    ]


def _metric_value_issues(lesson: Lesson) -> list[Issue]:
    declared = {m.id: m for m in lesson.metrics}
    found: list[Issue] = []
    for i, step in enumerate(lesson.steps):
        path = f"steps[{i}].metrics"
        missing = [m for m in declared if m not in step.metrics]
        extra = [m for m in step.metrics if m not in declared]
        if missing:
            found.append(
                Issue(
                    codes.METRIC_VALUES_MISMATCH,
                    path,
                    f"missing declared metrics: {', '.join(missing)}",
                )
            )
        if extra:
            found.append(
                Issue(codes.METRIC_VALUES_MISMATCH, path, f"undeclared metrics: {', '.join(extra)}")
            )
        for metric_id, value in step.metrics.items():
            if value is None:
                continue
            if value < 0:
                found.append(
                    Issue(
                        codes.METRIC_VALUE_INVALID,
                        f"{path}.{metric_id}",
                        f"value {value} is negative",
                    )
                )
            metric = declared.get(metric_id)
            if metric is not None and metric.format == "percent" and value > 1:
                found.append(
                    Issue(
                        codes.METRIC_VALUE_INVALID,
                        f"{path}.{metric_id}",
                        f"percent value {value} must be a fraction between 0 and 1",
                    )
                )
    return found


def _metric_unit_issues(lesson: Lesson) -> list[Issue]:
    return [
        Issue(
            codes.METRIC_UNIT_INVALID,
            f"metrics[{i}].unit",
            f"unit must be null for format '{m.format}' (got '{m.unit}')",
        )
        for i, m in enumerate(lesson.metrics)
        if m.format in _UNITLESS_FORMATS and m.unit is not None
    ]


def _chapter_order_issues(steps: Sequence[Step]) -> list[Issue]:
    found: list[Issue] = []
    last = len(steps) - 1
    if steps[0].chapter != "problem":
        found.append(
            Issue(
                codes.CHAPTER_ORDER,
                "steps[0].chapter",
                f"first step must be 'problem', not '{steps[0].chapter}'",
            )
        )
    if steps[last].chapter != "recap":
        found.append(
            Issue(
                codes.CHAPTER_ORDER,
                f"steps[{last}].chapter",
                f"last step must be 'recap', not '{steps[last].chapter}'",
            )
        )
    for i, step in enumerate(steps[:-1]):
        if step.chapter == "recap" and steps[i + 1].chapter != "recap":
            found.append(
                Issue(
                    codes.CHAPTER_ORDER, f"steps[{i}].chapter", "recap steps must all be at the end"
                )
            )
    if not any(s.chapter == "technique" for s in steps):
        found.append(
            Issue(codes.CHAPTER_ORDER, "steps", "lesson needs at least one 'technique' step")
        )
    return found


def _scene_issues(scene: Scene, cols: int, rows: int, path: str) -> list[Issue]:
    found: list[Issue] = []
    for name, ids in (
        ("entities", [e.id for e in scene.entities]),
        ("links", [li.id for li in scene.links]),
        ("flows", [f.id for f in scene.flows]),
        ("groups", [g.id for g in scene.groups]),
    ):
        found += _duplicate_ids(ids, f"{path}.{name}", codes.DUPLICATE_SCENE_ID, f"{name[:-1]} id")
    found += _placement_issues(scene, cols, rows, path)
    entity_ids = {e.id for e in scene.entities}
    found += _link_issues(scene, entity_ids, path)
    found += _link_crossing_warnings(scene, path)
    found += _flow_issues(scene, entity_ids, path)
    found += _group_issues(scene, entity_ids, path)
    return found


def _placement_issues(scene: Scene, cols: int, rows: int, path: str) -> list[Issue]:
    found: list[Issue] = []
    occupied: dict[tuple[int, int], str] = {}
    for i, e in enumerate(scene.entities):
        at = f"{path}.entities[{i}]"
        if e.col >= cols or e.row >= rows:
            found.append(
                Issue(
                    codes.ENTITY_OUT_OF_BOUNDS,
                    at,
                    f"entity '{e.id}' at ({e.col}, {e.row}) is outside the {cols}x{rows} grid",
                )
            )
        cell = (e.col, e.row)
        if cell in occupied:
            found.append(
                Issue(
                    codes.ENTITY_CELL_COLLISION,
                    at,
                    f"entity '{e.id}' shares cell ({e.col}, {e.row}) with '{occupied[cell]}'",
                )
            )
        else:
            occupied[cell] = e.id
    return found


def _link_issues(scene: Scene, entity_ids: set[str], path: str) -> list[Issue]:
    found: list[Issue] = []
    pairs: dict[frozenset[str], str] = {}
    for i, link in enumerate(scene.links):
        at = f"{path}.links[{i}]"
        for end in ("source", "target"):
            ref = getattr(link, end)
            if ref not in entity_ids:
                found.append(
                    Issue(
                        codes.LINK_UNKNOWN_ENTITY,
                        f"{at}.{end}",
                        f"link '{link.id}' points at unknown entity '{ref}'",
                    )
                )
        if link.source == link.target:
            found.append(
                Issue(
                    codes.LINK_SELF_LOOP, at, f"link '{link.id}' connects '{link.source}' to itself"
                )
            )
            continue
        pair = frozenset((link.source, link.target))
        if pair in pairs:
            found.append(
                Issue(
                    codes.DUPLICATE_LINK_PAIR,
                    at,
                    f"link '{link.id}' joins the same components as link '{pairs[pair]}'",
                )
            )
        else:
            pairs[pair] = link.id
    return found


def _link_crossing_warnings(scene: Scene, path: str) -> list[Issue]:
    cells = {e.id: (e.col, e.row) for e in scene.entities}
    found: list[Issue] = []
    for i, link in enumerate(scene.links):
        a, b = cells.get(link.source), cells.get(link.target)
        if a is None or b is None or a == b:
            continue
        for e in scene.entities:
            if e.id in (link.source, link.target) or not _segment_crosses_cell(
                a, b, (e.col, e.row)
            ):
                continue
            found.append(
                Issue(
                    codes.LINK_CROSSES_ENTITY,
                    f"{path}.links[{i}]",
                    f"link '{link.id}' passes through entity '{e.id}' at ({e.col}, {e.row})",
                    severity="warning",
                )
            )
    return found


def _segment_crosses_cell(a: tuple[int, int], b: tuple[int, int], cell: tuple[int, int]) -> bool:
    """Whether the straight segment between two cell centres enters the interior of `cell`.

    Exact (Liang-Barsky on fractions): grazing a corner does not count.
    """
    ax, ay = Fraction(2 * a[0] + 1, 2), Fraction(2 * a[1] + 1, 2)
    dx, dy = b[0] - a[0], b[1] - a[1]
    cx, cy = cell
    t_in, t_out = Fraction(0), Fraction(1)
    for p, q in ((-dx, ax - cx), (dx, cx + 1 - ax), (-dy, ay - cy), (dy, cy + 1 - ay)):
        if p == 0:
            if q <= 0:
                return False
        elif p < 0:
            t_in = max(t_in, q / p)
        else:
            t_out = min(t_out, q / p)
    return t_out > t_in


def _flow_issues(scene: Scene, entity_ids: set[str], path: str) -> list[Issue]:
    linked = {frozenset((li.source, li.target)) for li in scene.links}
    found: list[Issue] = []
    for i, flow in enumerate(scene.flows):
        at = f"{path}.flows[{i}].path"
        for j, ref in enumerate(flow.path):
            if ref not in entity_ids:
                found.append(
                    Issue(
                        codes.FLOW_UNKNOWN_ENTITY,
                        f"{at}[{j}]",
                        f"flow '{flow.id}' visits unknown entity '{ref}'",
                    )
                )
        for j in range(1, len(flow.path)):
            a, b = flow.path[j - 1], flow.path[j]
            if a in entity_ids and b in entity_ids and frozenset((a, b)) not in linked:
                found.append(
                    Issue(
                        codes.FLOW_NO_LINK,
                        f"{at}[{j}]",
                        f"flow '{flow.id}' travels from '{a}' to '{b}' but they are not linked",
                    )
                )
    return found


def _group_issues(scene: Scene, entity_ids: set[str], path: str) -> list[Issue]:
    found: list[Issue] = []
    owner: dict[str, str] = {}
    for i, group in enumerate(scene.groups):
        for j, member in enumerate(group.members):
            at = f"{path}.groups[{i}].members[{j}]"
            if member not in entity_ids:
                found.append(
                    Issue(
                        codes.GROUP_UNKNOWN_MEMBER,
                        at,
                        f"group '{group.id}' lists unknown entity '{member}'",
                    )
                )
            elif member in owner:
                found.append(
                    Issue(
                        codes.GROUP_OVERLAP,
                        at,
                        f"entity '{member}' is already in group '{owner[member]}'",
                    )
                )
            else:
                owner[member] = group.id
    return found


def _markdown_fields(lesson: Lesson) -> Iterable[tuple[str, str]]:
    for i, goal in enumerate(lesson.goals):
        yield f"goals[{i}].text", goal.text
    for i, step in enumerate(lesson.steps):
        for j, paragraph in enumerate(step.body):
            yield f"steps[{i}].body[{j}]", paragraph
        if step.callout is not None:
            yield f"steps[{i}].callout.text", step.callout.text
        for j, paragraph in enumerate(step.in_production):
            yield f"steps[{i}].in_production[{j}]", paragraph


def _raw_html_issues(lesson: Lesson) -> list[Issue]:
    found: list[Issue] = []
    for path, text in _markdown_fields(lesson):
        prose = [token.text for token in parse_inline(text) if token.type != "code"]
        match = next((m for m in map(_RAW_HTML.search, prose) if m), None)
        if match:
            snippet = match.string[match.start() : match.start() + 12]
            found.append(
                Issue(
                    codes.RAW_HTML,
                    path,
                    f"raw HTML is not allowed (found '{snippet}'); use inline Markdown",
                )
            )
    return found


def _in_production_issues(steps: Sequence[Step]) -> list[Issue]:
    if any(step.in_production for step in steps):
        return []
    return [
        Issue(codes.MISSING_IN_PRODUCTION, "steps", "at least one step needs 'in_production' text")
    ]


def _entity_kind_issues(steps: Sequence[Step]) -> list[Issue]:
    first_kind: dict[str, tuple[str, str]] = {}
    found: list[Issue] = []
    for i, step in enumerate(steps):
        for j, e in enumerate(step.scene.entities):
            if e.id not in first_kind:
                first_kind[e.id] = (e.kind, step.id)
                continue
            kind, first_step = first_kind[e.id]
            if e.kind != kind:
                found.append(
                    Issue(
                        codes.ENTITY_KIND_CHANGED,
                        f"steps[{i}].scene.entities[{j}].kind",
                        f"entity '{e.id}' is '{kind}' in step '{first_step}' but '{e.kind}' here",
                    )
                )
    return found


def _run_date_issues(lesson: Lesson, today: dt.date) -> list[Issue]:
    run_date = lesson.provenance.run_date
    if run_date <= today:
        return []
    return [
        Issue(
            codes.RUN_DATE_IN_FUTURE,
            "provenance.run_date",
            f"run date {run_date.isoformat()} is after today ({today.isoformat()})",
        )
    ]


def _url_scheme_issues(lesson: Lesson) -> list[Issue]:
    found: list[Issue] = []
    for i, step in enumerate(lesson.steps):
        if step.trace_url is not None and not step.trace_url.startswith("https://"):
            found.append(
                Issue(
                    codes.TRACE_URL_SCHEME,
                    f"steps[{i}].trace_url",
                    "trace_url must start with https://",
                )
            )
    for i, dataset in enumerate(lesson.provenance.datasets):
        if not dataset.url.startswith("https://"):
            found.append(
                Issue(
                    codes.TRACE_URL_SCHEME,
                    f"provenance.datasets[{i}].url",
                    "dataset url must start with https://",
                )
            )
    return found


def _code_length_issues(steps: Sequence[Step]) -> list[Issue]:
    found: list[Issue] = []
    for i, step in enumerate(steps):
        if step.code is None:
            continue
        lines = len(step.code.source.splitlines())
        if lines > MAX_CODE_LINES:
            found.append(
                Issue(
                    codes.CODE_TOO_LONG,
                    f"steps[{i}].code.source",
                    f"code has {lines} lines; the limit is {MAX_CODE_LINES}",
                )
            )
    return found


def _measurement_issues(steps: Sequence[Step]) -> list[Issue]:
    return [
        Issue(
            codes.MEASUREMENT_MISSING,
            f"steps[{i}].measurement",
            f"step '{step.id}' has measured numbers but no measurement (variant, sample size)",
        )
        for i, step in enumerate(steps)
        if step.measurement is None and any(v is not None for v in step.metrics.values())
    ]


# --- Catalog and cross-file rules ---------------------------------------------------------


def catalog_issues(catalog: Catalog) -> list[Issue]:
    found = _duplicate_ids(
        (t.id for t in catalog.tracks), "tracks", codes.DUPLICATE_CATALOG_ID, "track id"
    )
    seen: set[str] = set()
    for i, track in enumerate(catalog.tracks):
        for j, entry in enumerate(track.lessons):
            if entry.id in seen:
                found.append(
                    Issue(
                        codes.DUPLICATE_CATALOG_ID,
                        f"tracks[{i}].lessons[{j}].id",
                        f"lesson id '{entry.id}' is listed more than once",
                    )
                )
            seen.add(entry.id)
    return found


CATALOG_FILE = "catalog.json"


def lesson_file_name(lesson_id: str) -> str:
    return f"{lesson_id}.json"


def repository_issues(
    catalog: Catalog,
    lessons_by_file: Mapping[str, Lesson],
    lesson_errors_by_file: Mapping[str, Sequence[Issue]],
    files: Mapping[str, str],
) -> list[Issue]:
    """Cross-file rules C2-C4, X3, X4.

    `files` maps every file name in the lessons directory (catalog included) to its raw text;
    `lessons_by_file` holds the lesson files that parsed and validated, `lesson_errors_by_file`
    the ones that did not.
    """
    found: list[Issue] = []
    entries = [entry for track in catalog.tracks for entry in track.lessons]
    listed = {entry.id for entry in entries}
    entry_paths = {
        entry.id: f"tracks[{i}].lessons[{j}]"
        for i, track in enumerate(catalog.tracks)
        for j, entry in enumerate(track.lessons)
    }

    for entry in entries:
        name = lesson_file_name(entry.id)
        path = entry_paths[entry.id]
        lesson = lessons_by_file.get(name)
        if entry.status == "ready":
            reason = _not_ready_reason(name, lesson, lesson_errors_by_file)
            if reason:
                found.append(
                    Issue(
                        codes.READY_LESSON_INVALID,
                        f"{path}.status",
                        f"'{entry.id}' is ready but {reason}",
                    ).in_file(CATALOG_FILE)
                )
        if lesson is not None and lesson.title != entry.title:
            found.append(
                Issue(
                    codes.CATALOG_TITLE_MISMATCH,
                    f"{path}.title",
                    f"catalog title '{entry.title}' differs from lesson title '{lesson.title}'",
                ).in_file(CATALOG_FILE)
            )

    for name in sorted(files):
        if name == CATALOG_FILE:
            continue
        stem = name.removesuffix(".json")
        if stem not in listed:
            found.append(
                Issue(
                    codes.ORPHAN_LESSON_FILE, "", f"lesson file is not listed in {CATALOG_FILE}"
                ).in_file(name)
            )
        lesson = lessons_by_file.get(name)
        if lesson is None:
            continue
        if lesson.id != stem:
            found.append(
                Issue(
                    codes.LESSON_ID_FILENAME_MISMATCH,
                    "id",
                    f"lesson id '{lesson.id}' does not match file name '{name}'",
                ).in_file(name)
            )
        if not is_canonical(files[name], lesson):
            found.append(_not_canonical(name))

    if CATALOG_FILE in files and not is_canonical(files[CATALOG_FILE], catalog):
        found.append(_not_canonical(CATALOG_FILE))
    return found


def _not_ready_reason(
    name: str, lesson: Lesson | None, errors: Mapping[str, Sequence[Issue]]
) -> str | None:
    if name in errors:
        return f"{name} does not validate"
    if lesson is None:
        return f"{name} does not exist"
    if lesson.provenance.placeholder:
        return "its numbers are placeholders (provenance.placeholder is true)"
    return None


def _not_canonical(name: str) -> Issue:
    return Issue(
        codes.NOT_CANONICAL, "", "file is not in canonical form; run `lesson-contract fmt`"
    ).in_file(name)
