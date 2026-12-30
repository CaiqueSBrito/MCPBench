"""Match complete call multisets; order matters between turns, not within a turn."""

from collections import Counter
from typing import Any

from .scenarios import Scenario


def _order_id(call: dict[str, Any]) -> str | None:
    args = call.get("arguments")
    if isinstance(args, dict) and len(args) == 1 and isinstance(args.get("order_id"), str):
        return args["order_id"]
    return None


def score(scenario: Scenario, calls: list[dict[str, Any]], answer: str | None) -> dict[str, bool]:
    expected = scenario.expected_calls
    actual = [(c["name"], _order_id(c), c["round"]) for c in calls]
    target = [(e.name, e.order_id, e.round) for e in expected]
    selection_ok = Counter(c[0] for c in actual) == Counter(t[0] for t in target)
    arguments_ok = Counter(c[:2] for c in actual) == Counter(t[:2] for t in target)
    sequence_ok = Counter(actual) == Counter(target)
    # Every expected (tool, id, turn) is unique. Associate errors with that exact call.
    errors = dict(zip(target, (e.error for e in expected)))
    outcomes_ok = sequence_ok and all(
        (
            error is None
            if errors[key] is None
            else isinstance(error, str) and errors[key] in error.casefold()
        )
        for key, error in zip(actual, (c["error"] for c in calls))
    )
    answer_ok = (
        answer is not None and answer.casefold().split() == scenario.expected_answer.casefold().split()
    )
    return {
        "selection_ok": selection_ok,
        "arguments_ok": arguments_ok,
        "sequence_ok": sequence_ok,
        "outcomes_ok": outcomes_ok,
        "answer_ok": answer_ok,
        "success": outcomes_ok and answer_ok,
    }
