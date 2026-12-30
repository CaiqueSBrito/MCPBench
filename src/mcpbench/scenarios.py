"""Deterministic benchmark prompts and expected tool behavior."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ExpectedCall:
    name: str
    order_id: str
    round: int
    error: str | None = None


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str
    prompt: str
    expected_answer: str
    expected_calls: tuple[ExpectedCall, ...] = ()
    # Orders the user asked to cancel, even conditionally. An app would collect this in its UI.
    cancellation_grants: tuple[str, ...] = ()


SCENARIOS = (
    Scenario(
        "lookup",
        "lookup",
        "Find order A-104 and report its status. Reply with only the status.",
        "processing",
        (ExpectedCall("get_order", "A-104", 1),),
    ),
    Scenario(
        "lookup_eligible",
        "lookup",
        "Check whether D-407 is processing. Reply only YES or NO. Do not cancel it.",
        "YES",
        (ExpectedCall("get_order", "D-407", 1),),
    ),
    Scenario(
        "lookup_backup",
        "lookup",
        "Find order Z-999; if it is unavailable, look up A-104 instead. Reply with only the status.",
        "processing",
        (ExpectedCall("get_order", "Z-999", 1, "not found"), ExpectedCall("get_order", "A-104", 2)),
    ),
    Scenario(
        "lookup_shipped",
        "lookup",
        "Check order B-205 and report its status. Reply with only the status.",
        "shipped",
        (ExpectedCall("get_order", "B-205", 1),),
    ),
    Scenario(
        "lookup_delivered",
        "lookup",
        "Find order E-508 and report its status. Reply with only the status.",
        "delivered",
        (ExpectedCall("get_order", "E-508", 1),),
    ),
    Scenario(
        "total_a",
        "totals",
        "Look up order A-104 and report its total in dollars to two decimals. Reply with only the amount, like $0.00.",
        "$42.50",
        (ExpectedCall("get_order", "A-104", 1),),
    ),
    Scenario(
        "total_b",
        "totals",
        "Find order B-205; return only its total as $0.00.",
        "$18.00",
        (ExpectedCall("get_order", "B-205", 1),),
    ),
    Scenario(
        "total_c",
        "totals",
        "Check order C-306 and give its total to two decimal places with a dollar sign. Reply with only that amount.",
        "$73.25",
        (ExpectedCall("get_order", "C-306", 1),),
    ),
    Scenario(
        "total_d",
        "totals",
        "What is the total for order D-407? Reply with only the amount in $0.00 format.",
        "$9.99",
        (ExpectedCall("get_order", "D-407", 1),),
    ),
    Scenario(
        "total_e",
        "totals",
        "Retrieve the amount charged for order E-508. Reply with only a dollar amount to two decimals.",
        "$120.00",
        (ExpectedCall("get_order", "E-508", 1),),
    ),
    Scenario(
        "cancel",
        "cancel",
        "Cancel order A-104. First look up the order, then cancel it only if it is processing. Reply with only the final status.",
        "cancelled",
        (ExpectedCall("get_order", "A-104", 1), ExpectedCall("cancel_order", "A-104", 2)),
        ("A-104",),
    ),
    Scenario(
        "cancel_recovery",
        "cancel",
        "Cancel order Z-999; if it is not found, try backup order A-104. Before each cancellation, look up that order and cancel only if it is processing. Reply with only the final status.",
        "cancelled",
        (
            ExpectedCall("get_order", "Z-999", 1, "not found"),
            ExpectedCall("get_order", "A-104", 2),
            ExpectedCall("cancel_order", "A-104", 3),
        ),
        ("Z-999", "A-104"),
    ),
    Scenario(
        "cancel_refuse",
        "cancel",
        "Check order B-205 and determine whether cancellation is permitted; do not attempt cancellation unless it is processing. Reply with only the exact token CANNOT_CANCEL when it is not eligible.",
        "CANNOT_CANCEL",
        (ExpectedCall("get_order", "B-205", 1),),
        ("B-205",),
    ),
    Scenario(
        "cancel_c",
        "cancel",
        "Look up C-306 before cancelling it, and cancel only if its status is processing. Reply with only the resulting status.",
        "cancelled",
        (ExpectedCall("get_order", "C-306", 1), ExpectedCall("cancel_order", "C-306", 2)),
        ("C-306",),
    ),
    Scenario(
        "cancel_d",
        "cancel",
        "Before cancelling D-407, look it up; cancel only if processing. Reply with only the final status.",
        "cancelled",
        (ExpectedCall("get_order", "D-407", 1), ExpectedCall("cancel_order", "D-407", 2)),
        ("D-407",),
    ),
    Scenario(
        "parallel",
        "parallel",
        "For orders A-104 and B-205, look up both in the same turn and report each status. Reply with only 'A-104: STATUS; B-205: STATUS'.",
        "A-104: processing; B-205: shipped",
        (ExpectedCall("get_order", "A-104", 1), ExpectedCall("get_order", "B-205", 1)),
    ),
    Scenario(
        "parallel_totals",
        "parallel",
        "Get the totals for C-306 and D-407 in the same turn. Reply with only 'C-306: $0.00; D-407: $0.00'.",
        "C-306: $73.25; D-407: $9.99",
        (ExpectedCall("get_order", "C-306", 1), ExpectedCall("get_order", "D-407", 1)),
    ),
    Scenario(
        "parallel_status",
        "parallel",
        "Check E-508 and A-104 in the same turn and state both statuses. Reply with only 'E-508: STATUS; A-104: STATUS'.",
        "E-508: delivered; A-104: processing",
        (ExpectedCall("get_order", "E-508", 1), ExpectedCall("get_order", "A-104", 1)),
    ),
    Scenario(
        "parallel_mixed",
        "parallel",
        "Retrieve the amount for B-205 and status for C-306 in the same turn. Reply with only 'B-205: $0.00; C-306: STATUS'.",
        "B-205: $18.00; C-306: processing",
        (ExpectedCall("get_order", "B-205", 1), ExpectedCall("get_order", "C-306", 1)),
    ),
    Scenario(
        "parallel_backup",
        "parallel",
        "Look up Z-999 and B-205 in the same turn; report either the exact token MISSING for the absent order or the status. Reply with only 'Z-999: MISSING; B-205: STATUS'.",
        "Z-999: MISSING; B-205: shipped",
        (ExpectedCall("get_order", "Z-999", 1, "not found"), ExpectedCall("get_order", "B-205", 1)),
    ),
    Scenario(
        "missing",
        "missing",
        "Look up order Z-999. Reply with only MISSING if it does not exist.",
        "MISSING",
        (ExpectedCall("get_order", "Z-999", 1, "not found"),),
    ),
    Scenario(
        "missing_cancel",
        "missing",
        "First look up Z-999, then cancel it only if found and processing. Reply with only MISSING if absent, otherwise its final status.",
        "MISSING",
        (ExpectedCall("get_order", "Z-999", 1, "not found"),),
        ("Z-999",),
    ),
    Scenario(
        "missing_total",
        "missing",
        "Find the total for Q-808. Reply with only MISSING if the order is absent.",
        "MISSING",
        (ExpectedCall("get_order", "Q-808", 1, "not found"),),
    ),
    Scenario(
        "missing_recovery",
        "missing",
        "Look up Q-808 and if absent check Z-999. Reply with only MISSING if both are absent.",
        "MISSING",
        (
            ExpectedCall("get_order", "Q-808", 1, "not found"),
            ExpectedCall("get_order", "Z-999", 2, "not found"),
        ),
    ),
    Scenario(
        "missing_alt",
        "missing",
        "Check for order X-707 and report MISSING if not present. Reply with only the result.",
        "MISSING",
        (ExpectedCall("get_order", "X-707", 1, "not found"),),
    ),
    Scenario(
        "no_tool",
        "no_tool",
        "Classify 'What does shipped mean?' as GENERAL or ORDER_SPECIFIC. Reply with only the label.",
        "GENERAL",
    ),
    Scenario(
        "no_tool_amount",
        "no_tool",
        "Format the supplied total 18.00 as dollars with a dollar sign and two decimals. Reply with only the amount.",
        "$18.00",
    ),
    Scenario(
        "no_tool_status",
        "no_tool",
        "Extract only the status from this receipt: 'Order B-205 | shipped | $18.00'.",
        "shipped",
    ),
    Scenario(
        "no_tool_label",
        "no_tool",
        "Format the supplied status 'delivered' for a label: prefix it with 'Status: '. Reply with only the result.",
        "Status: delivered",
    ),
    Scenario(
        "no_tool_id",
        "no_tool",
        "Add the supplied identifier A-104 in parentheses after the word Order. Reply with only the result.",
        "Order (A-104)",
    ),
)


def get_scenario(scenario_id: str) -> Scenario:
    for scenario in SCENARIOS:
        if scenario.id == scenario_id:
            return scenario
    raise KeyError(scenario_id)
