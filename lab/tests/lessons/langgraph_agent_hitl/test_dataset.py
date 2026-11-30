"""Tasks parse from source text; nothing is imported or executed."""

from __future__ import annotations

import pytest

from lab.lessons.langgraph_agent_hitl.dataset import (
    UnsupportedTaskSyntax,
    eligible,
    parse_tasks,
    task_id,
    task_stratum,
    wrap_brief,
)
from tests.lessons.langgraph_agent_hitl.fixtures import tasks_source


def test_task_file_is_parsed_without_executing_code() -> None:
    tasks = parse_tasks(tasks_source())
    assert len(tasks) == 3
    assert task_id(tasks[0].index) == "retail-test-000"
    assert all(eligible(t) for t in tasks)
    assert task_stratum(tasks[0]) == "cancel"
    assert task_stratum(tasks[1]) == "return"
    assert task_stratum(tasks[2]) == "exchange"


def test_a_task_file_with_an_import_outside_the_whitelist_is_refused() -> None:
    bad = "import os\nfrom tau_bench.types import Action, Task\nTASKS_TEST = []\n"
    with pytest.raises(UnsupportedTaskSyntax):
        parse_tasks(bad)


def test_wrap_brief_states_the_customer_will_not_reply() -> None:
    text = wrap_brief("Cancel my order.")
    assert "will not reply" in text
    assert text.endswith("Cancel my order.")
