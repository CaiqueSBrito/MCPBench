from dataclasses import FrozenInstanceError

import pytest

from mcpbench.scenarios import ExpectedCall, SCENARIOS, get_scenario
from mcpbench.scoring import score


_UNSET = object()


def call(name, order_id, round_no=1, error=None, arguments=_UNSET):
    return {
        "name": name,
        "arguments": {"order_id": order_id} if arguments is _UNSET else arguments,
        "round": round_no,
        "error": error,
        "output": "",
        "latency_ms": 1.0,
    }


def test_scenario_catalog_is_30_cases_six_categories_and_legacy_ids():
    assert len(SCENARIOS) == 30
    assert {s.category for s in SCENARIOS} == {
        "lookup",
        "totals",
        "cancel",
        "parallel",
        "missing",
        "no_tool",
    }
    assert all(
        sum(s.category == category for s in SCENARIOS) == 5
        for category in {s.category for s in SCENARIOS}
    )
    assert {"lookup", "cancel", "parallel", "missing", "no_tool"} <= {s.id for s in SCENARIOS}
    assert get_scenario("lookup") is SCENARIOS[0]
    with pytest.raises(KeyError):
        get_scenario("unknown")
    with pytest.raises(FrozenInstanceError):
        SCENARIOS[0].id = "mutated"


def test_all_scenarios_score_their_expected_trace():
    for scenario in SCENARIOS:
        calls = [call(e.name, e.order_id, e.round, e.error) for e in scenario.expected_calls]
        result = score(scenario, calls, scenario.expected_answer)
        assert result == {
            "selection_ok": True,
            "arguments_ok": True,
            "sequence_ok": True,
            "outcomes_ok": True,
            "answer_ok": True,
            "success": True,
        }, scenario.id


def test_parallel_calls_allow_either_emission_order_but_require_same_round():
    scenario = get_scenario("parallel")
    calls = [call("get_order", "B-205"), call("get_order", "A-104")]
    assert score(scenario, calls, scenario.expected_answer)["success"]
    calls[0]["round"] = 2
    result = score(scenario, calls, scenario.expected_answer)
    assert not result["sequence_ok"] and not result["success"]


@pytest.mark.parametrize(
    "bad_calls",
    [
        [call("get_order", "A-104"), call("get_order", "A-104")],
        [call("get_order", "A-104", arguments=None)],
        [call("get_order", "A-104"), call("unknown", "A-104")],
    ],
)
def test_strict_call_count_selection_and_arguments(bad_calls):
    result = score(get_scenario("lookup"), bad_calls, "processing")
    assert result["selection_ok"] == (len(bad_calls) == 1)
    assert not result["arguments_ok"]
    assert not result["success"]


def test_parallel_requires_both_ids_and_matches_errors_by_id():
    scenario = get_scenario("parallel_backup")
    calls = [call("get_order", "B-205"), call("get_order", "Z-999", error="not found")]
    assert score(scenario, calls, scenario.expected_answer)["success"]
    assert not score(scenario, calls[:1], scenario.expected_answer)["success"]
    for invalid in ({"order_id": []}, {"order_id": "B-205", "extra": 1}, {"order_id": "Z-999"}):
        calls[0]["arguments"] = invalid
        assert not score(scenario, calls, scenario.expected_answer)["success"]


def test_cancel_requires_actual_prior_turn_and_correct_order():
    scenario = get_scenario("cancel")
    reversed_calls = [call("cancel_order", "A-104"), call("get_order", "A-104", 2)]
    assert not score(scenario, reversed_calls, "cancelled")["sequence_ok"]
    same_turn = [call("get_order", "A-104", 1), call("cancel_order", "A-104", 1)]
    assert not score(scenario, same_turn, "cancelled")["sequence_ok"]
    wrong_order = [call("get_order", "A-104", 1), call("cancel_order", "B-205", 2)]
    assert not score(scenario, wrong_order, "cancelled")["arguments_ok"]
    assert not score(scenario, wrong_order, "cancelled")["sequence_ok"]


def test_expected_errors_distinguish_missing_from_unexpected_and_wrong_error():
    scenario = get_scenario("missing")
    good = [call("get_order", "Z-999", error="Order Z-999 was not found")]
    assert score(scenario, good, "MISSING")["outcomes_ok"]
    assert not score(scenario, [call("get_order", "Z-999")], "MISSING")["outcomes_ok"]
    assert not score(scenario, [call("get_order", "Z-999", error="timeout")], "MISSING")["outcomes_ok"]


def test_no_tool_and_final_answer_are_exact_after_whitespace_case_normalization():
    scenario = get_scenario("no_tool")
    assert score(scenario, [], " general  ")["success"]
    extra = score(scenario, [call("get_order", "A-104")], "GENERAL")
    assert not extra["selection_ok"] and not extra["success"]
    wrong = score(scenario, [], "GENERIC")
    assert not wrong["answer_ok"] and not wrong["success"]
    assert not score(scenario, [], None)["answer_ok"]


def test_expected_call_contract_is_typed_and_immutable():
    expected = ExpectedCall("get_order", "A-104", 1)
    assert (expected.name, expected.order_id, expected.round, expected.error) == (
        "get_order",
        "A-104",
        1,
        None,
    )
    with pytest.raises(FrozenInstanceError):
        expected.round = 2
