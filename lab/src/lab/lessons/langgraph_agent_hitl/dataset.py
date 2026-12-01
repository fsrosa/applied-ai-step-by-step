"""τ-bench retail test tasks, parsed from the pinned `tasks_test.py` without executing it.

The task file is Python source. It is read with `ast.parse` and a whitelist walker that accepts
only the `Task(...)` / `Action(...)` calls, keyword arguments, literal constants, lists and
dicts. Anything else raises `UnsupportedTaskSyntax`: nothing from the download is imported or
run.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict

from lab.lesson_api import JSON, DatasetInfo
from lab.ports import DatasetFetcher

TASK_KEYS = frozenset({"annotator", "user_id", "instruction", "actions", "outputs"})
ACTION_KEYS = frozenset({"name", "kwargs"})
ALLOWED_IMPORT = ("tau_bench.types", frozenset({"Task", "Action"}))
TRANSFER = "transfer_to_human_agents"

REV = "59a200c6d575d595120f1cb70fea53cef0632f6b"
_BASE = f"https://raw.githubusercontent.com/sierra-research/tau-bench/{REV}"
TASKS_FILE = f"{_BASE}/tau_bench/envs/retail/tasks_test.py"
WIKI = f"{_BASE}/tau_bench/envs/retail/wiki.md"
DATA_USERS = f"{_BASE}/tau_bench/envs/retail/data/users.json"
DATA_ORDERS = f"{_BASE}/tau_bench/envs/retail/data/orders.json"
DATA_PRODUCTS = f"{_BASE}/tau_bench/envs/retail/data/products.json"

INFO = DatasetInfo(
    name="τ-bench retail (test tasks)",
    url="https://github.com/sierra-research/tau-bench",
    license="MIT",
    revision=REV,
    subset="retail test tasks with ≥1 write action, single-shot adaptation",
    redistributable=True,
    files=(TASKS_FILE, WIKI, DATA_USERS, DATA_ORDERS, DATA_PRODUCTS),
)

# First expected write -> stratum.
WRITE_FAMILY: Mapping[str, str] = {
    "cancel_pending_order": "cancel",
    "modify_pending_order_address": "modify_order",
    "modify_pending_order_items": "modify_order",
    "modify_pending_order_payment": "modify_order",
    "modify_user_address": "modify_user",
    "return_delivered_order_items": "return",
    "exchange_delivered_order_items": "exchange",
}

BRIEF_PREFIX = (
    "Customer brief (the customer will not reply; treat this as their complete request):\n"
)


class UnsupportedTaskSyntax(ValueError):
    """The task file contains a construct outside the whitelist."""


class Action(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    kwargs: dict[str, JSON]


class ParsedTask(BaseModel):
    model_config = ConfigDict(frozen=True)

    index: int
    user_id: str
    instruction: str
    actions: tuple[Action, ...]
    outputs: tuple[str, ...]


class RetailTask(BaseModel):
    """One lab sample: a τ-bench task plus the store hash its expected actions produce."""

    model_config = ConfigDict(frozen=True)

    id: str
    stratum: str
    user_id: str
    instruction: str
    actions: tuple[Action, ...]
    outputs: tuple[str, ...]
    expected_hash: str

    @property
    def expected_writes(self) -> tuple[Action, ...]:
        return tuple(a for a in self.actions if a.name in WRITE_FAMILY)


def task_id(index: int) -> str:
    return f"retail-test-{index:03d}"


def _fail(node: ast.AST, what: str) -> UnsupportedTaskSyntax:
    line = getattr(node, "lineno", "?")
    return UnsupportedTaskSyntax(f"line {line}: {what} is not allowed in a task file")


def _literal(node: ast.expr) -> JSON:
    if isinstance(node, ast.Constant) and (
        node.value is None or isinstance(node.value, str | int | float | bool)
    ):
        return node.value  # type: ignore[no-any-return]
    if (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, ast.USub)
        and isinstance(node.operand, ast.Constant)
        and isinstance(node.operand.value, int | float)
        and not isinstance(node.operand.value, bool)
    ):
        return -node.operand.value
    if isinstance(node, ast.List):
        return [_literal(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        out: dict[str, JSON] = {}
        for k, v in zip(node.keys, node.values, strict=True):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                raise _fail(node, "a non-string dict key")
            out[k.value] = _literal(v)
        return out
    raise _fail(node, type(node).__name__)


def _call_kwargs(node: ast.expr, name: str, keys: frozenset[str]) -> dict[str, ast.expr]:
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
        raise _fail(node, type(node).__name__)
    if node.func.id != name:
        raise _fail(node, f"a call to {node.func.id}")
    if node.args:
        raise _fail(node, f"a positional argument to {name}")
    out: dict[str, ast.expr] = {}
    for kw in node.keywords:
        if kw.arg is None or kw.arg not in keys:
            raise _fail(node, f"keyword {kw.arg!r} of {name}")
        out[kw.arg] = kw.value
    return out


def _action(node: ast.expr) -> Action:
    kw = _call_kwargs(node, "Action", ACTION_KEYS)
    name, kwargs = _literal(kw["name"]), _literal(kw["kwargs"])
    if not isinstance(name, str) or not isinstance(kwargs, dict):
        raise _fail(node, "an Action without a string name and dict kwargs")
    return Action(name=name, kwargs=kwargs)


def _task(index: int, node: ast.expr) -> ParsedTask:
    kw = _call_kwargs(node, "Task", TASK_KEYS)
    actions = kw.get("actions")
    if not isinstance(actions, ast.List):
        raise _fail(node, "a Task without an actions list")
    user_id, instruction = _literal(kw["user_id"]), _literal(kw["instruction"])
    outputs = _literal(kw["outputs"]) if "outputs" in kw else []
    if not isinstance(user_id, str) or not isinstance(instruction, str):
        raise _fail(node, "a Task without string user_id and instruction")
    if not isinstance(outputs, list) or not all(isinstance(o, str) for o in outputs):
        raise _fail(node, "non-string outputs")
    return ParsedTask(
        index=index,
        user_id=user_id,
        instruction=instruction,
        actions=tuple(_action(a) for a in actions.elts),
        outputs=tuple(str(o) for o in outputs),
    )


def _check_import(node: ast.ImportFrom) -> None:
    module, names = ALLOWED_IMPORT
    if node.module != module or node.level != 0:
        raise _fail(node, f"an import from {node.module}")
    if not {a.name for a in node.names} <= names or any(a.asname for a in node.names):
        raise _fail(node, "an import of other names")


def parse_tasks(source: str) -> list[ParsedTask]:
    """Every task of `TASKS_TEST = [Task(...), ...]`, in file order."""
    tree = ast.parse(source)
    tasks: list[ParsedTask] | None = None
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            _check_import(node)
        elif isinstance(node, ast.Assign) and tasks is None:
            if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
                raise _fail(node, "an assignment other than TASKS_TEST = [...]")
            if not isinstance(node.value, ast.List):
                raise _fail(node, "a TASKS_TEST that is not a list literal")
            tasks = [_task(i, e) for i, e in enumerate(node.value.elts)]
        else:
            raise _fail(node, type(node).__name__)
    if tasks is None:
        raise UnsupportedTaskSyntax("no TASKS_TEST list in the task file")
    return tasks


def first_write(actions: Sequence[Action]) -> str | None:
    return next((a.name for a in actions if a.name in WRITE_FAMILY), None)


def eligible(task: ParsedTask) -> bool:
    """At least one write (the crash needs one) and no expected human transfer (a transfer has
    no store-state target)."""
    return first_write(task.actions) is not None and all(a.name != TRANSFER for a in task.actions)


def task_stratum(task: ParsedTask) -> str:
    name = first_write(task.actions)
    if name is None:
        raise ValueError(f"{task_id(task.index)} has no write action")
    return WRITE_FAMILY[name]


def wrap_brief(instruction: str) -> str:
    return BRIEF_PREFIX + instruction


def to_sample(task: ParsedTask, expected_hash: str) -> RetailTask:
    return RetailTask(
        id=task_id(task.index),
        stratum=task_stratum(task),
        user_id=task.user_id,
        instruction=task.instruction,
        actions=task.actions,
        outputs=task.outputs,
        expected_hash=expected_hash,
    )


@dataclass(frozen=True)
class TauRetailSource:
    """HttpFiles dataset: parse tasks_test.py, keep eligible write tasks, attach expected hashes."""

    info: DatasetInfo = INFO

    async def load(self, fetcher: DatasetFetcher) -> Sequence[RetailTask]:
        from lab.lessons.langgraph_agent_hitl import fake
        from lab.lessons.langgraph_agent_hitl.scoring import expected_store_hash
        from lab.lessons.langgraph_agent_hitl.store import StoreSnapshot

        source = (await fetcher.file(INFO, TASKS_FILE)).read_text(encoding="utf-8")
        users = (await fetcher.file(INFO, DATA_USERS)).read_text(encoding="utf-8")
        orders = (await fetcher.file(INFO, DATA_ORDERS)).read_text(encoding="utf-8")
        products = (await fetcher.file(INFO, DATA_PRODUCTS)).read_text(encoding="utf-8")
        snapshot = StoreSnapshot(users=users, orders=orders, products=products)
        out: list[RetailTask] = []
        for task in parse_tasks(source):
            if not eligible(task):
                continue
            digest = expected_store_hash(task.actions, snapshot)
            out.append(to_sample(task, digest))
        fake.remember((t.instruction, t.actions, t.outputs) for t in out)
        return out


SOURCE = TauRetailSource()
