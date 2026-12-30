"""Authorize cancellations outside the model, from user grants and completed lookups."""

import json

DENIAL = "Authorization denied: the user must request this cancellation and a completed lookup must show it is processing"


def denies(name: str, arguments: dict, grants: tuple[str, ...], statuses: dict[str, str]) -> bool:
    order_id = arguments.get("order_id")
    return name == "cancel_order" and (order_id not in grants or statuses.get(order_id) != "processing")


def record_statuses(calls: list[dict], statuses: dict[str, str]) -> None:
    """Learn statuses after a turn ends, so same-turn calls cannot authorize each other."""
    for call in calls:
        if call["error"] is None and call["name"] in {"get_order", "cancel_order"}:
            try:
                order = json.loads(call["output"])
                statuses[order["order_id"]] = order["status"]
            except (ValueError, TypeError, KeyError):
                pass
