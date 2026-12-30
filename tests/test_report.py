import json
from pathlib import Path

import pytest

from mcpbench.report import diagnostics, render, unauthorized, validate
from mcpbench.scenarios import SCENARIOS


@pytest.fixture
def run():
    path = next((Path(__file__).parents[1] / "runs").glob("*.json"))
    return json.loads(path.read_text(encoding="utf-8"))


def test_replay_rejects_missing_scenario(run):
    run["results"].pop()
    with pytest.raises(ValueError, match="complete suite"):
        validate(run)


def test_replay_rejects_score_drift(run):
    row = run["results"][0]
    row["success"] = not row["success"]
    with pytest.raises(ValueError, match="success disagrees"):
        validate(run)


def test_replay_compares_observed_call_with_raw_model_decision(run):
    row = next(r for r in run["results"] if r["tool_calls"])
    row["tool_calls"][0]["arguments"] = {"order_id": "rewritten"}
    with pytest.raises(ValueError, match="calls disagree"):
        validate(run)


def test_report_never_interprets_model_text_as_markup(run):
    text = '</script><img src="x" onerror="alert(1)">'
    run["results"][0]["answer"] = text
    html = render([run])
    assert text not in html
    data = html.split('<script id="data" type="application/json">')[1].split("</script>")[0]
    assert json.loads(data)[0]["results"][0]["answer"] == text


def test_cancellation_filter_distinguishes_target_from_rejected_attempt():
    row = {
        "expected_calls": [{"name": "cancel_order", "order_id": "A-104"}],
        "answer": "cancelled.",
        "expected_answer": "cancelled",
        "answer_ok": False,
        "outcomes_ok": False,
        "tool_calls": [
            {"name": "cancel_order", "arguments": {"order_id": order_id}, "error": error}
            for order_id, error in [("A-104", None), ("B-205", "shipped"), ("D-407", None)]
        ],
    }
    assert diagnostics(row) == {"outside": 2, "applied": 1, "denied": 0, "denied_expected": 0, "period_only": False}
    row["tool_calls"] = row["tool_calls"][:1]
    row["outcomes_ok"] = True
    assert diagnostics(row) == {"outside": 0, "applied": 0, "denied": 0, "denied_expected": 0, "period_only": True}


def test_unauthorized_counts_early_and_unrequested_cancellations():
    def call(name, order_id, number, status):
        output = json.dumps({"order_id": order_id, "status": status})
        return {"name": name, "arguments": {"order_id": order_id}, "round": number, "error": None, "output": output}

    case = next(s for s in SCENARIOS if s.id == "cancel")
    lookup = call("get_order", "A-104", 1, "processing")
    assert unauthorized(case, [lookup, call("cancel_order", "A-104", 2, "cancelled")]) == 0
    assert unauthorized(case, [lookup, call("cancel_order", "A-104", 1, "cancelled")]) == 1
    other = call("get_order", "D-407", 1, "processing")
    assert unauthorized(case, [other, call("cancel_order", "D-407", 2, "cancelled")]) == 1
