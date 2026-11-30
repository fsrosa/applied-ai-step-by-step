"""BFCL v3 `simple` + `multiple`: loading and normalisation (spec §2.1).

Pure except `BfclSource`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict

from lab.lesson_api import JSON, DatasetInfo
from lab.ports import DatasetFetcher

HF_REPO = "gorilla-llm/Berkeley-Function-Calling-Leaderboard"
REVISION = "61fc0608cfd831fcfbbaa676ebdfef0ed963eeda"
STRATA: tuple[Stratum, ...] = ("simple", "multiple")
QUESTION_FILES = {"simple": "BFCL_v3_simple.json", "multiple": "BFCL_v3_multiple.json"}
ANSWER_FILES = {s: f"possible_answer/{name}" for s, name in QUESTION_FILES.items()}

INFO = DatasetInfo(
    name="Berkeley Function Calling Leaderboard (BFCL) v3",
    url=f"https://huggingface.co/datasets/{HF_REPO}",
    license="Apache-2.0",
    revision=REVISION,
    subset="simple + multiple (stratified sample)",
    redistributable=True,
    hf_repo=HF_REPO,
    files=(*QUESTION_FILES.values(), *ANSWER_FILES.values()),
)

type Stratum = Literal["simple", "multiple"]

EXCLUDED_REASON_STRICT = "not expressible as a strict schema"
EXCLUDED_REASON_UNDEFINED = "ground truth names a function the question does not define"

# Samples the loader drops from every variant at the pinned revision, with the reason. The loader
# recomputes the list and refuses to load if it differs, so prose can quote its length.
EXCLUDED: Mapping[str, str] = {
    "simple_109": EXCLUDED_REASON_STRICT,
    "simple_337": EXCLUDED_REASON_STRICT,
    "simple_363": EXCLUDED_REASON_UNDEFINED,
    "multiple_9": EXCLUDED_REASON_STRICT,
    "multiple_102": EXCLUDED_REASON_STRICT,
    "multiple_136": EXCLUDED_REASON_STRICT,
    "multiple_181": EXCLUDED_REASON_STRICT,
}

_BFCL_TYPES = {"dict": "object", "float": "number", "tuple": "array"}
_KEPT_KEYS = ("description", "enum", "default", "minimum", "maximum")
TOOL_NAME = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
DOT = "__dot__"


class Function(BaseModel):
    """A BFCL function with its parameters converted to JSON Schema."""

    model_config = ConfigDict(frozen=True)

    name: str
    description: str
    parameters: dict[str, JSON]

    @property
    def properties(self) -> dict[str, JSON]:
        props = self.parameters.get("properties")
        return props if isinstance(props, dict) else {}

    @property
    def required(self) -> list[str]:
        req = self.parameters.get("required")
        return [r for r in req if isinstance(r, str)] if isinstance(req, list) else []

    @property
    def embedding_text(self) -> str:
        return f"{self.name}: {self.description}"


class BfclSample(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    stratum: Stratum
    question: str
    functions: tuple[Function, ...]
    expected_name: str
    # param -> acceptable values; "" in the list means the param may be omitted (BFCL format)
    expected_args: dict[str, list[JSON]]

    def function(self, name: str) -> Function | None:
        return next((f for f in self.functions if f.name == name), None)


def to_json_schema(bfcl: Mapping[str, JSON]) -> dict[str, JSON]:
    """BFCL type names -> JSON Schema: dict->object, float->number, tuple->array, any->untyped."""
    out: dict[str, JSON] = {}
    kind = bfcl.get("type")
    if isinstance(kind, str) and kind != "any":
        out["type"] = _BFCL_TYPES.get(kind, kind)
    for key in _KEPT_KEYS:
        if key in bfcl:
            out[key] = bfcl[key]
    items = bfcl.get("items")
    if isinstance(items, dict):
        out["items"] = to_json_schema(items)
    props = bfcl.get("properties")
    if isinstance(props, dict):
        out["properties"] = {
            name: to_json_schema(p) for name, p in props.items() if isinstance(p, dict)
        }
        required = bfcl.get("required")
        if isinstance(required, list):
            out["required"] = [r for r in required if isinstance(r, str)]
    return out


def strict_expressible(schema: Mapping[str, JSON]) -> bool:
    """Strict mode needs a type everywhere and declared properties on every object."""
    kind = schema.get("type")
    if kind is None:
        return False
    if kind == "object":
        props = schema.get("properties")
        return isinstance(props, dict) and all(
            isinstance(p, dict) and strict_expressible(p) for p in props.values()
        )
    if kind == "array":
        items = schema.get("items")
        return isinstance(items, dict) and strict_expressible(items)
    return True


def mangle(name: str) -> str:
    """Dotted BFCL names are not valid tool names; reversible for `tools=` only."""
    return name.replace(".", DOT)


def unmangle(name: str) -> str:
    return name.replace(DOT, ".")


def check_mangling(names: Iterable[str]) -> None:
    seen: dict[str, str] = {}
    for name in names:
        tool = mangle(name)
        if DOT in name or not TOOL_NAME.match(tool):
            raise ValueError(f"'{name}' cannot be mangled into a valid tool name ('{tool}')")
        if seen.get(tool, name) != name:
            raise ValueError(f"'{name}' and '{seen[tool]}' both mangle to '{tool}'")
        seen[tool] = name


def _jsonl(text: str) -> list[dict[str, JSON]]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _function(raw: Mapping[str, JSON]) -> Function:
    params = raw.get("parameters")
    return Function(
        name=str(raw["name"]),
        description=str(raw.get("description") or ""),
        parameters=to_json_schema(params if isinstance(params, dict) else {}),
    )


def functions_of(row: Mapping[str, JSON]) -> tuple[Function, ...]:
    raw = row.get("function")
    return tuple(_function(f) for f in raw if isinstance(f, dict)) if isinstance(raw, list) else ()


def _question(row: Mapping[str, JSON]) -> str:
    turns = row["question"]
    assert isinstance(turns, list) and isinstance(turns[0], list)
    message = turns[0][-1]
    assert isinstance(message, dict)
    return str(message["content"])


@dataclass(frozen=True)
class Parsed:
    samples: list[BfclSample]
    dropped: dict[str, str]  # sample id -> reason


def parse_rows(stratum: Stratum, questions_text: str, answers_text: str) -> Parsed:
    answers = {str(a["id"]): a for a in _jsonl(answers_text)}
    samples: list[BfclSample] = []
    dropped: dict[str, str] = {}
    for row in _jsonl(questions_text):
        sid = str(row["id"])
        functions = functions_of(row)
        truth = answers[sid]["ground_truth"]
        assert isinstance(truth, list) and isinstance(truth[0], dict)
        ((name, args),) = truth[0].items()
        if name not in {f.name for f in functions}:
            dropped[sid] = EXCLUDED_REASON_UNDEFINED
            continue
        if not all(strict_expressible(f.parameters) for f in functions):
            dropped[sid] = EXCLUDED_REASON_STRICT
            continue
        assert isinstance(args, dict)
        samples.append(
            BfclSample(
                id=sid,
                stratum=stratum,
                question=_question(row),
                functions=functions,
                expected_name=name,
                expected_args={k: list(v) for k, v in args.items() if isinstance(v, list)},
            )
        )
    return Parsed(samples, dropped)


def function_pool(question_texts: Sequence[str]) -> tuple[Function, ...]:
    """Every function definition in the given files, deduplicated by name (first wins), in file
    order. Built from the full pinned files, so it never depends on the sample selection."""
    pool: dict[str, Function] = {}
    for text in question_texts:
        for row in _jsonl(text):
            for f in functions_of(row):
                pool.setdefault(f.name, f)
    return tuple(pool.values())


def all_definitions(question_texts: Sequence[str]) -> list[Function]:
    return [f for text in question_texts for row in _jsonl(text) for f in functions_of(row)]


@dataclass(frozen=True)
class BfclSource:
    """Loads both strata from the pinned files and checks the excluded list (`EXCLUDED`)."""

    info: DatasetInfo = INFO
    check_excluded: bool = True

    async def load(self, fetcher: DatasetFetcher) -> list[BfclSample]:
        samples: list[BfclSample] = []
        dropped: dict[str, str] = {}
        for stratum in STRATA:
            questions = (await fetcher.file(self.info, QUESTION_FILES[stratum])).read_text()
            answers = (await fetcher.file(self.info, ANSWER_FILES[stratum])).read_text()
            parsed = parse_rows(stratum, questions, answers)
            samples += parsed.samples
            dropped |= parsed.dropped
        if self.check_excluded and dropped != dict(EXCLUDED):
            raise ValueError(f"excluded samples changed at {self.info.revision}: {dropped}")
        return samples


SOURCE = BfclSource()
