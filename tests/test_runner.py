from mcpbench.runner import _contains_subsequence, _estimate_cost
from mcpbench.scenarios import get_scenario


def test_sequence_requires_order_but_allows_interleaving():
    assert _contains_subsequence(["get_order", "get_order", "cancel_order"], ("get_order", "cancel_order"))
    assert not _contains_subsequence(["cancel_order", "get_order"], ("get_order", "cancel_order"))


def test_cost_is_unknown_without_both_rates():
    assert _estimate_cost({"prompt_tokens": 100, "completion_tokens": 20}, "1", None) is None
    assert _estimate_cost({"prompt_tokens": 100, "completion_tokens": 20}, "2", "4") == 0.00028


def test_scenario_contracts_include_no_tool_and_recovery_cases():
    assert get_scenario("no_tool").expected_tools == ()
    assert get_scenario("missing").expected_args == {"order_id": "Z-999"}
    assert get_scenario("cancel").expected_sequence == ("get_order", "cancel_order")
