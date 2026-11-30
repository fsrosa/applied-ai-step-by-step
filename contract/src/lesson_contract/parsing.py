"""Turns raw file text into a model or a list of issues, never raising."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

from pydantic import BaseModel, ValidationError

from lesson_contract import issues as codes
from lesson_contract.issues import ContractViolation, Issue


def format_loc(loc: Sequence[int | str]) -> str:
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}" if out else part
    return out


def parse_document[M: BaseModel](
    model: type[M], text: str, today: dt.date
) -> tuple[M | None, list[Issue]]:
    try:
        return model.model_validate_json(text, context={"today": today}), []
    except ValidationError as err:
        return None, issues_from_error(err)


def issues_from_error(err: ValidationError) -> list[Issue]:
    found: list[Issue] = []
    for detail in err.errors():
        cause = (detail.get("ctx") or {}).get("error")
        if isinstance(cause, ContractViolation):
            found += cause.issues
        elif detail["type"] == "json_invalid":
            found.append(Issue(codes.INVALID_JSON, "", detail["msg"]))
        else:
            found.append(Issue(codes.INVALID_SHAPE, format_loc(detail["loc"]), detail["msg"]))
    return found
