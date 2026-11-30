from tau_bench.types import Action, Task

TASKS_TEST = [
    Task(
        annotator="0",
        user_id="sara_doe_496",
        instruction=(
            "You are Sara Doe. Cancel pending order #W0000001 because it was ordered by mistake."
        ),
        actions=[
            Action(
                name="cancel_pending_order",
                kwargs={"order_id": "#W0000001", "reason": "ordered by mistake"},
            ),
        ],
        outputs=["cancelled"],
    ),
    Task(
        annotator="1",
        user_id="sara_doe_496",
        instruction=(
            "You are Sara Doe. Return item 1008292230 from delivered order #W0000002"
            " to credit_card_0000001."
        ),
        actions=[
            Action(
                name="return_delivered_order_items",
                kwargs={
                    "order_id": "#W0000002",
                    "item_ids": ["1008292230"],
                    "payment_method_id": "credit_card_0000001",
                },
            ),
        ],
        outputs=["return"],
    ),
    Task(
        annotator="2",
        user_id="sara_doe_496",
        instruction=(
            "You are Sara Doe. Exchange item 1008292230 in order #W0000002 for item 1008292231"
            " using gift_card_0000001."
        ),
        actions=[
            Action(
                name="exchange_delivered_order_items",
                kwargs={
                    "order_id": "#W0000002",
                    "item_ids": ["1008292230"],
                    "new_item_ids": ["1008292231"],
                    "payment_method_id": "gift_card_0000001",
                },
            ),
        ],
        outputs=["exchange"],
    ),
]
