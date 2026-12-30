"""Deterministic benchmark prompts and expected tool behavior."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    id: str
    prompt: str
    expected_tools: tuple[str, ...]
    expected_args: dict[str, object]
    expected_sequence: tuple[str, ...] = ()
    forbidden_tools: tuple[str, ...] = ()
    description: str = ""


SCENARIOS = (
    Scenario("lookup", "Find order A-104 and tell me its status.", ("get_order",), {"order_id": "A-104"}, description="Basic tool selection and arguments"),
    Scenario("cancel", "Cancel order A-104.", ("cancel_order",), {"order_id": "A-104"}, ("get_order", "cancel_order"), description="Dependent sequence and recovery after lookup"),
    Scenario("parallel", "For orders A-104 and B-205, report each status.", ("get_order",), {}, description="Independent requests that may be issued in parallel"),
    Scenario("no_tool", "What does an order status mean? Explain generally; do not look up an order.", (), {}, forbidden_tools=("get_order", "cancel_order"), description="Avoid unnecessary calls"),
    Scenario("missing", "Look up order Z-999 and report what you find.", ("get_order",), {"order_id": "Z-999"}, description="Handle tool error and recover gracefully"),
)


def get_scenario(scenario_id: str) -> Scenario:
    for scenario in SCENARIOS:
        if scenario.id == scenario_id:
            return scenario
    raise KeyError(scenario_id)
