"""Python ports of the τ-bench retail tools (the `think` tool is dropped).

Ported from https://github.com/sierra-research/tau-bench (commit 59a200c6), files
`tau_bench/envs/retail/tools/*.py`. Copyright (c) 2024 Sierra, MIT License. Logic, error strings
and tool descriptions follow upstream; `calculate` evaluates arithmetic with an AST walker
instead of `eval`. Write tools take an idempotency key: a replayed call with a key that was
already applied returns the stored result and changes nothing.
"""

from __future__ import annotations

import ast
import json
import operator
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from lab.lessons.langgraph_agent_hitl.store import RetailStore

type Data = dict[str, Any]
type Tool = Callable[..., str]

ERROR_PREFIX = "Error"
TRANSFER = "transfer_to_human_agents"


def is_error(result: str) -> bool:
    return result.startswith(ERROR_PREFIX) or result.startswith("Unknown action")


# --- Read tools --------------------------------------------------------------------------

_ARITHMETIC: Mapping[type, Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


def _arith(node: ast.expr) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _ARITHMETIC:
        return _ARITHMETIC[type(node.op)](_arith(node.left), _arith(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = _arith(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    raise ValueError("invalid syntax")


def calculate(data: Data, expression: str) -> str:
    if not all(char in "0123456789+-*/(). " for char in expression):
        return "Error: invalid characters in expression"
    try:
        return str(round(_arith(ast.parse(expression, mode="eval").body), 2))
    except Exception as e:
        return f"Error: {e}"


def find_user_id_by_email(data: Data, email: str) -> str:
    for user_id, profile in data["users"].items():
        if profile["email"].lower() == email.lower():
            return str(user_id)
    return "Error: user not found"


def find_user_id_by_name_zip(data: Data, first_name: str, last_name: str, zip: str) -> str:
    for user_id, profile in data["users"].items():
        if (
            profile["name"]["first_name"].lower() == first_name.lower()
            and profile["name"]["last_name"].lower() == last_name.lower()
            and profile["address"]["zip"] == zip
        ):
            return str(user_id)
    return "Error: user not found"


def get_order_details(data: Data, order_id: str) -> str:
    if order_id in data["orders"]:
        return json.dumps(data["orders"][order_id])
    return "Error: order not found"


def get_product_details(data: Data, product_id: str) -> str:
    if product_id in data["products"]:
        return json.dumps(data["products"][product_id])
    return "Error: product not found"


def get_user_details(data: Data, user_id: str) -> str:
    if user_id in data["users"]:
        return json.dumps(data["users"][user_id])
    return "Error: user not found"


def list_all_product_types(data: Data) -> str:
    products = {p["name"]: p["product_id"] for p in data["products"].values()}
    return json.dumps(dict(sorted(products.items())))


def transfer_to_human_agents(data: Data, summary: str) -> str:
    return "Transfer successful"


# --- Write tools -------------------------------------------------------------------------


def cancel_pending_order(data: Data, order_id: str, reason: str) -> str:
    orders = data["orders"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "pending":
        return "Error: non-pending order cannot be cancelled"
    if reason not in ["no longer needed", "ordered by mistake"]:
        return "Error: invalid reason"
    refunds = []
    for payment in order["payment_history"]:
        payment_id = payment["payment_method_id"]
        refunds.append(
            {
                "transaction_type": "refund",
                "amount": payment["amount"],
                "payment_method_id": payment_id,
            }
        )
        if "gift_card" in payment_id:
            method = data["users"][order["user_id"]]["payment_methods"][payment_id]
            method["balance"] += payment["amount"]
            method["balance"] = round(method["balance"], 2)
    order["status"] = "cancelled"
    order["cancel_reason"] = reason
    order["payment_history"].extend(refunds)
    return json.dumps(order)


def _price_difference(
    data: Data, order: dict[str, Any], item_ids: list[str], new_item_ids: list[str]
) -> float | str:
    """Shared checks of exchange and modify-items; an error string, or the price difference."""
    all_item_ids = [item["item_id"] for item in order["items"]]
    for item_id in item_ids:
        if item_ids.count(item_id) > all_item_ids.count(item_id):
            return f"Error: {item_id} not found"
    if len(item_ids) != len(new_item_ids):
        return "Error: the number of items to be exchanged should match"
    diff_price: float = 0
    for item_id, new_item_id in zip(item_ids, new_item_ids, strict=True):
        item = next(i for i in order["items"] if i["item_id"] == item_id)
        variants = data["products"][item["product_id"]]["variants"]
        if not (new_item_id in variants and variants[new_item_id]["available"]):
            return f"Error: new item {new_item_id} not found or available"
        diff_price += variants[new_item_id]["price"] - item["price"]
    return diff_price


def exchange_delivered_order_items(
    data: Data, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
) -> str:
    orders, users = data["orders"], data["users"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "delivered":
        return "Error: non-delivered order cannot be exchanged"
    diff = _price_difference(data, order, item_ids, new_item_ids)
    if isinstance(diff, str):
        return diff
    diff_price = round(diff, 2)
    if payment_method_id not in users[order["user_id"]]["payment_methods"]:
        return "Error: payment method not found"
    method = users[order["user_id"]]["payment_methods"][payment_method_id]
    if method["source"] == "gift_card" and method["balance"] < diff_price:
        return "Error: insufficient gift card balance to pay for the price difference"
    order["status"] = "exchange requested"
    order["exchange_items"] = sorted(item_ids)
    order["exchange_new_items"] = sorted(new_item_ids)
    order["exchange_payment_method_id"] = payment_method_id
    order["exchange_price_difference"] = diff_price
    return json.dumps(order)


def modify_pending_order_address(
    data: Data,
    order_id: str,
    address1: str,
    address2: str,
    city: str,
    state: str,
    country: str,
    zip: str,
) -> str:
    orders = data["orders"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "pending":
        return "Error: non-pending order cannot be modified"
    order["address"] = {
        "address1": address1,
        "address2": address2,
        "city": city,
        "state": state,
        "country": country,
        "zip": zip,
    }
    return json.dumps(order)


def modify_pending_order_items(
    data: Data, order_id: str, item_ids: list[str], new_item_ids: list[str], payment_method_id: str
) -> str:
    products, orders, users = data["products"], data["orders"], data["users"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "pending":
        return "Error: non-pending order cannot be modified"
    diff = _price_difference(data, order, item_ids, new_item_ids)
    if isinstance(diff, str):
        return diff
    if payment_method_id not in users[order["user_id"]]["payment_methods"]:
        return "Error: payment method not found"
    method = users[order["user_id"]]["payment_methods"][payment_method_id]
    if method["source"] == "gift_card" and method["balance"] < diff:
        return "Error: insufficient gift card balance to pay for the new item"
    order["payment_history"].append(
        {
            "transaction_type": "payment" if diff > 0 else "refund",
            "amount": abs(diff),
            "payment_method_id": payment_method_id,
        }
    )
    if method["source"] == "gift_card":
        method["balance"] -= diff
        method["balance"] = round(method["balance"], 2)
    for item_id, new_item_id in zip(item_ids, new_item_ids, strict=True):
        item = next(i for i in order["items"] if i["item_id"] == item_id)
        variant = products[item["product_id"]]["variants"][new_item_id]
        item["item_id"] = new_item_id
        item["price"] = variant["price"]
        item["options"] = variant["options"]
    order["status"] = "pending (item modified)"
    return json.dumps(order)


def modify_pending_order_payment(data: Data, order_id: str, payment_method_id: str) -> str:
    orders = data["orders"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "pending":
        return "Error: non-pending order cannot be modified"
    methods = data["users"][order["user_id"]]["payment_methods"]
    if payment_method_id not in methods:
        return "Error: payment method not found"
    history = order["payment_history"]
    if len(history) > 1 or history[0]["transaction_type"] != "payment":
        return "Error: there should be exactly one payment for a pending order"
    if history[0]["payment_method_id"] == payment_method_id:
        return "Error: the new payment method should be different from the current one"
    amount = history[0]["amount"]
    method = methods[payment_method_id]
    if method["source"] == "gift_card" and method["balance"] < amount:
        return "Error: insufficient gift card balance to pay for the order"
    old_id = history[0]["payment_method_id"]
    history.extend(
        [
            {
                "transaction_type": "payment",
                "amount": amount,
                "payment_method_id": payment_method_id,
            },
            {"transaction_type": "refund", "amount": amount, "payment_method_id": old_id},
        ]
    )
    if method["source"] == "gift_card":
        method["balance"] -= amount
        method["balance"] = round(method["balance"], 2)
    if "gift_card" in old_id:
        methods[old_id]["balance"] += amount
        methods[old_id]["balance"] = round(methods[old_id]["balance"], 2)
    return json.dumps(order)


def modify_user_address(
    data: Data,
    user_id: str,
    address1: str,
    address2: str,
    city: str,
    state: str,
    country: str,
    zip: str,
) -> str:
    users = data["users"]
    if user_id not in users:
        return "Error: user not found"
    user = users[user_id]
    user["address"] = {
        "address1": address1,
        "address2": address2,
        "city": city,
        "state": state,
        "country": country,
        "zip": zip,
    }
    return json.dumps(user)


def return_delivered_order_items(
    data: Data, order_id: str, item_ids: list[str], payment_method_id: str
) -> str:
    orders = data["orders"]
    if order_id not in orders:
        return "Error: order not found"
    order = orders[order_id]
    if order["status"] != "delivered":
        return "Error: non-delivered order cannot be returned"
    if payment_method_id not in data["users"][order["user_id"]]["payment_methods"]:
        return "Error: payment method not found"
    if (
        "gift_card" not in payment_method_id
        and payment_method_id != order["payment_history"][0]["payment_method_id"]
    ):
        return "Error: payment method should be either the original payment method or a gift card"
    all_item_ids = [item["item_id"] for item in order["items"]]
    for item_id in item_ids:
        if item_ids.count(item_id) > all_item_ids.count(item_id):
            return "Error: some item not found"
    order["status"] = "return requested"
    order["return_items"] = sorted(item_ids)
    order["return_payment_method_id"] = payment_method_id
    return json.dumps(order)


READ_TOOLS: Mapping[str, Tool] = {
    "calculate": calculate,
    "find_user_id_by_email": find_user_id_by_email,
    "find_user_id_by_name_zip": find_user_id_by_name_zip,
    "get_order_details": get_order_details,
    "get_product_details": get_product_details,
    "get_user_details": get_user_details,
    "list_all_product_types": list_all_product_types,
}
WRITE_TOOLS: Mapping[str, Tool] = {
    "cancel_pending_order": cancel_pending_order,
    "exchange_delivered_order_items": exchange_delivered_order_items,
    "modify_pending_order_address": modify_pending_order_address,
    "modify_pending_order_items": modify_pending_order_items,
    "modify_pending_order_payment": modify_pending_order_payment,
    "modify_user_address": modify_user_address,
    "return_delivered_order_items": return_delivered_order_items,
}
ALL_TOOLS: Mapping[str, Tool] = {**READ_TOOLS, **WRITE_TOOLS, TRANSFER: transfer_to_human_agents}


@dataclass(frozen=True)
class ToolOutcome:
    result: str
    replayed: bool = False  # a write whose idempotency key was already applied

    @property
    def ok(self) -> bool:
        return not is_error(self.result)


def run_tool(
    store: RetailStore, name: str, args: Mapping[str, Any], *, idempotency_key: str | None = None
) -> ToolOutcome:
    """Runs one tool against the store, as τ-bench's environment step does: unknown tools and
    exceptions become result strings. A write with an already applied key is not run again."""
    tool = ALL_TOOLS.get(name)
    if tool is None:
        return ToolOutcome(f"Unknown action {name}")
    if name in WRITE_TOOLS and idempotency_key is not None:
        done = store.applied.get(idempotency_key)
        if done is not None:
            return ToolOutcome(done, replayed=True)
    try:
        result = tool(store.data, **args)
    except Exception as e:
        result = f"Error: {e}"
    if name in WRITE_TOOLS and idempotency_key is not None:
        store.applied[idempotency_key] = result
    return ToolOutcome(result)


# --- Schemas the model sees (upstream `get_info`, verbatim descriptions) -------------------

_ORDER_ID = {
    "type": "string",
    "description": (
        "The order id, such as '#W0000000'. Be careful there is a '#' symbol at the beginning of"
        " the order id."
    ),
}
_PAYMENT_ID = {
    "type": "string",
    "description": (
        "The payment method id to pay or receive refund for the item price difference, such as"
        " 'gift_card_0000000' or 'credit_card_0000000'. These can be looked up from the user or"
        " order details."
    ),
}
_ADDRESS = {
    "address1": {
        "type": "string",
        "description": "The first line of the address, such as '123 Main St'.",
    },
    "address2": {
        "type": "string",
        "description": "The second line of the address, such as 'Apt 1' or ''.",
    },
    "city": {"type": "string", "description": "The city, such as 'San Francisco'."},
    "state": {"type": "string", "description": "The state, such as 'CA'."},
    "country": {"type": "string", "description": "The country, such as 'USA'."},
    "zip": {"type": "string", "description": "The zip code, such as '12345'."},
}
_CONFIRM = (
    "The agent needs to explain the {what} detail and ask for explicit user confirmation (yes/no)"
    " to proceed."
)


def _ids(description: str) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "string"}, "description": description}


def _schema(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(properties),
            },
        },
    }


TOOL_SCHEMAS: tuple[dict[str, Any], ...] = (
    _schema(
        "calculate",
        "Calculate the result of a mathematical expression.",
        {
            "expression": {
                "type": "string",
                "description": (
                    "The mathematical expression to calculate, such as '2 + 2'. The expression"
                    " can contain numbers, operators (+, -, *, /), parentheses, and spaces."
                ),
            }
        },
    ),
    _schema(
        "cancel_pending_order",
        "Cancel a pending order. If the order is already processed or delivered, it cannot be"
        " cancelled. The agent needs to explain the cancellation detail and ask for explicit user"
        " confirmation (yes/no) to proceed. If the user confirms, the order status will be"
        " changed to 'cancelled' and the payment will be refunded. The refund will be added to"
        " the user's gift card balance immediately if the payment was made using a gift card,"
        " otherwise the refund would take 5-7 business days to process. The function returns"
        " the order details after the cancellation.",
        {
            "order_id": _ORDER_ID,
            "reason": {
                "type": "string",
                "enum": ["no longer needed", "ordered by mistake"],
                "description": (
                    "The reason for cancellation, which should be either 'no longer needed' or"
                    " 'ordered by mistake'."
                ),
            },
        },
    ),
    _schema(
        "exchange_delivered_order_items",
        "Exchange items in a delivered order to new items of the same product type. For a"
        " delivered order, return or exchange can be only done once by the agent. "
        + _CONFIRM.format(what="exchange"),
        {
            "order_id": _ORDER_ID,
            "item_ids": _ids(
                "The item ids to be exchanged, each such as '1008292230'. There could be"
                " duplicate items in the list."
            ),
            "new_item_ids": _ids(
                "The item ids to be exchanged for, each such as '1008292230'. There could be"
                " duplicate items in the list. Each new item id should match the item id in the"
                " same position and be of the same product."
            ),
            "payment_method_id": _PAYMENT_ID,
        },
    ),
    _schema(
        "find_user_id_by_email",
        "Find user id by email. If the user is not found, the function will return an error"
        " message.",
        {
            "email": {
                "type": "string",
                "description": "The email of the user, such as 'something@example.com'.",
            }
        },
    ),
    _schema(
        "find_user_id_by_name_zip",
        "Find user id by first name, last name, and zip code. If the user is not found, the"
        " function will return an error message. By default, find user id by email, and only"
        " call this function if the user is not found by email or cannot remember email.",
        {
            "first_name": {
                "type": "string",
                "description": "The first name of the customer, such as 'John'.",
            },
            "last_name": {
                "type": "string",
                "description": "The last name of the customer, such as 'Doe'.",
            },
            "zip": {
                "type": "string",
                "description": "The zip code of the customer, such as '12345'.",
            },
        },
    ),
    _schema(
        "get_order_details",
        "Get the status and details of an order.",
        {"order_id": _ORDER_ID},
    ),
    _schema(
        "get_product_details",
        "Get the inventory details of a product.",
        {
            "product_id": {
                "type": "string",
                "description": (
                    "The product id, such as '6086499569'. Be careful the product id is"
                    " different from the item id."
                ),
            }
        },
    ),
    _schema(
        "get_user_details",
        "Get the details of a user, including their orders.",
        {"user_id": {"type": "string", "description": "The user id, such as 'sara_doe_496'."}},
    ),
    _schema(
        "list_all_product_types",
        "List the name and product id of all product types. Each product type has a variety of"
        " different items with unique item ids and options. There are only 50 product types in"
        " the store.",
        {},
    ),
    _schema(
        "modify_pending_order_address",
        "Modify the shipping address of a pending order. " + _CONFIRM.format(what="modification"),
        {"order_id": _ORDER_ID, **_ADDRESS},
    ),
    _schema(
        "modify_pending_order_items",
        "Modify items in a pending order to new items of the same product type. For a pending"
        " order, this function can only be called once. " + _CONFIRM.format(what="exchange"),
        {
            "order_id": _ORDER_ID,
            "item_ids": _ids(
                "The item ids to be modified, each such as '1008292230'. There could be"
                " duplicate items in the list."
            ),
            "new_item_ids": _ids(
                "The item ids to be modified for, each such as '1008292230'. There could be"
                " duplicate items in the list. Each new item id should match the item id in the"
                " same position and be of the same product."
            ),
            "payment_method_id": _PAYMENT_ID,
        },
    ),
    _schema(
        "modify_pending_order_payment",
        "Modify the payment method of a pending order. " + _CONFIRM.format(what="modification"),
        {"order_id": _ORDER_ID, "payment_method_id": _PAYMENT_ID},
    ),
    _schema(
        "modify_user_address",
        "Modify the default address of a user. " + _CONFIRM.format(what="modification"),
        {
            "user_id": {"type": "string", "description": "The user id, such as 'sara_doe_496'."},
            **_ADDRESS,
        },
    ),
    _schema(
        "return_delivered_order_items",
        "Return some items of a delivered order. The order status will be changed to 'return"
        " requested'. " + _CONFIRM.format(what="return") + " The user will receive follow-up"
        " email for how and where to return the item.",
        {
            "order_id": _ORDER_ID,
            "item_ids": _ids(
                "The item ids to be returned, each such as '1008292230'. There could be"
                " duplicate items in the list."
            ),
            "payment_method_id": _PAYMENT_ID,
        },
    ),
    _schema(
        "transfer_to_human_agents",
        "Transfer the user to a human agent, with a summary of the user's issue. Only transfer"
        " if the user explicitly asks for a human agent, or if the user's issue cannot be"
        " resolved by the agent with the available tools.",
        {"summary": {"type": "string", "description": "A summary of the user's issue."}},
    ),
)
