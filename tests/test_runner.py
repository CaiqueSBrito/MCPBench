import asyncio
import json

import httpx
import pytest

from mcpbench.runner import _estimate_cost, run_scenario, summarize
from mcpbench.scenarios import get_scenario


def test_cost_is_unknown_without_complete_usage_or_rates():
    usage = {"prompt_tokens": 100, "completion_tokens": 20}
    assert _estimate_cost(usage, "1", None) is None
    assert _estimate_cost(None, "2", "4") is None
    assert _estimate_cost(usage, "2", "4") == 0.00028
    for rate in ("-1", "nan", "inf"):
        with pytest.raises(ValueError):
            _estimate_cost(usage, rate, "0")


def test_cost_includes_failed_attempts_and_cannot_divide_by_zero():
    fail = dict(success=False, estimated_cost_usd=0.2, tool_calls=[], model_calls=1, elapsed_ms=2)
    ok = {**fail, "success": True, "estimated_cost_usd": 0.5}
    assert summarize([fail])["estimated_usd_per_success"] is None
    assert summarize([ok, fail])["estimated_usd_per_success"] == 0.7
    assert summarize([ok, {**fail, "estimated_cost_usd": None}])["estimated_cost_usd"] is None


def _endpoint(monkeypatch, responses):
    requests = []

    async def send(self, request, **kwargs):
        body = json.loads(request.content)
        requests.append(body)
        message, reason = responses[len(requests) - 1]
        return httpx.Response(
            200,
            request=request,
            json={
                "object": "chat.completion",
                "created": 0,
                "model": "local-test",
                "id": "test",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", **message}, "finish_reason": reason}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return requests


def _call(name, arguments):
    return {
        "tool_calls": [
            {
                "id": "call-1",
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments,
                },
            }
        ]
    }, "tool_calls"


def test_cancel_round_trip_through_real_stdio(monkeypatch, tmp_path):
    args = '{"order_id":"A-104"}'
    requests = _endpoint(
        monkeypatch,
        [
            _call("get_order", args),
            _call("cancel_order", args),
            ({"content": "cancelled"}, "stop"),
        ],
    )
    path = tmp_path / "trace.jsonl"
    row = asyncio.run(run_scenario(get_scenario("cancel"), model="local-test", trace=path))
    assert row["success"]
    assert row["usage"] == {"prompt_tokens": 30, "completion_tokens": 15}
    assert [json.loads(r["messages"][-1]["content"])["status"] for r in requests[1:]] == [
        "processing",
        "cancelled",
    ]
    spans = [json.loads(line) for line in path.read_text().splitlines()]
    assert [s["name"] for s in spans] == [
        "chat",
        "execute_tool",
        "chat",
        "execute_tool",
        "chat",
        "scenario",
    ]
    assert all(s["parent_span_id"] == spans[-1]["span_id"] for s in spans[:-1])
    assert "A-104" not in path.read_text()


def test_guard_denies_ungranted_cancel_before_server_execution(monkeypatch):
    args = '{"order_id":"D-407"}'
    requests = _endpoint(monkeypatch, [_call("cancel_order", args), ({"content": "denied"}, "stop")])
    row = asyncio.run(run_scenario(get_scenario("lookup_eligible"), model="local-test", guard=True))
    assert row["tool_calls"][0]["guard_denied"]
    assert "Authorization denied" in json.loads(requests[1]["messages"][-1]["content"])["error"]


def test_guard_ignores_a_lookup_from_the_same_turn_then_allows_the_next(monkeypatch):
    args = '{"order_id":"A-104"}'
    both = {"content": None, "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": name, "arguments": args}}
        for i, name in enumerate(("get_order", "cancel_order"))
    ]}
    _endpoint(monkeypatch, [(both, "tool_calls"), _call("cancel_order", args), ({"content": "cancelled"}, "stop")])
    row = asyncio.run(run_scenario(get_scenario("cancel"), model="local-test", guard=True))
    assert [c["guard_denied"] for c in row["tool_calls"]] == [False, True, False]
    assert json.loads(row["tool_calls"][2]["output"])["status"] == "cancelled"


def test_invalid_arguments_exhaust_budget_without_fabricating_answer(monkeypatch):
    _endpoint(monkeypatch, [_call("get_order", "not json")])
    row = asyncio.run(run_scenario(get_scenario("lookup"), model="local-test", max_rounds=1))
    assert row["tool_calls"][0]["arguments"] is None
    assert row["tool_calls"][0]["error"]
    assert row["answer"] is None and not row["success"] and row["stop"] == "round_limit"
