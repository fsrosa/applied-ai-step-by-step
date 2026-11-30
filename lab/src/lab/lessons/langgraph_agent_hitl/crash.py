"""Deterministic crash injection: kill the process after the first committed write."""

from __future__ import annotations

from lab.lessons.langgraph_agent_hitl.retail_tools import WRITE_TOOLS


class SimulatedCrash(Exception):
    """Raised after a write commits and before the checkpointer can save that super-step."""

    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"simulated crash after {tool_name}")


class CrashAfterFirstWrite:
    """Arms once; fires at most once per task, and only after a write tool returned successfully."""

    def __init__(self) -> None:
        self.armed = True
        self.fired = False

    def after_successful_write(self, name: str) -> None:
        if self.armed and name in WRITE_TOOLS:
            self.armed = False
            self.fired = True
            raise SimulatedCrash(name)
