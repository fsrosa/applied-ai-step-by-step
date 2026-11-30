"""The committed MultiWOZ subset (4 goals + DB rows) and helpers to build outputs."""

from __future__ import annotations

import io
import json
import zipfile
from functools import cache
from pathlib import Path
from typing import Any

from lab.lessons.multi_agent_supervisor_mcp.db import TravelDB
from lab.lessons.multi_agent_supervisor_mcp.goals import TravelGoal, eligible_test_goals
from lab.lessons.multi_agent_supervisor_mcp.scoring import ToolEvent, TravelOutput, collect_evidence
from lab.lessons.multi_agent_supervisor_mcp.tools import TravelTools

ROOT = Path(__file__).parents[2] / "fixtures" / "datasets" / "multi-agent-supervisor-mcp"
DB_PATH = ROOT / "db.json"


@cache
def raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((ROOT / "goals.json").read_text())
    return data


@cache
def db() -> TravelDB:
    return TravelDB.load(DB_PATH)


def tools() -> TravelTools:
    return TravelTools(db())


def goals() -> dict[str, TravelGoal]:
    found = eligible_test_goals(raw()["dialogues"], raw()["test_ids"])
    return {g.id: g for g in found}


def goal(goal_id: str) -> TravelGoal:
    return goals()[goal_id]


def archive_bytes() -> bytes:
    """A miniature MultiWOZ_2.1.zip with the archive's layout."""
    buf = io.BytesIO()
    tables = json.loads(DB_PATH.read_text())
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("MultiWOZ_2.1/data.json", json.dumps(raw()["dialogues"]))
        z.writestr("MultiWOZ_2.1/testListFile.txt", "\n".join(raw()["test_ids"]) + "\n")
        for name, rows in tables.items():
            z.writestr(f"MultiWOZ_2.1/{name}_db.json", json.dumps(rows))
    return buf.getvalue()


def event(tool: str, agent: str = "agent", **args: Any) -> ToolEvent:
    """Runs the real tool so the event carries its real result."""
    result = tools().method(tool)(**args)
    return ToolEvent(
        agent=agent,
        name=tool,
        args=args,
        result=result,
        ok=not result.startswith("Error:"),
    )


def output(reply: str, *trace: ToolEvent, **fields: Any) -> TravelOutput:
    evidence = collect_evidence(db(), reply, trace)
    return TravelOutput(reply=reply, trace=list(trace), **evidence, **fields)


def ref(result: str) -> str:
    return result.rsplit("Reference: ", 1)[1].rstrip(".")
