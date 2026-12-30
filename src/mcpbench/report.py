"""Validate full-suite runs and produce a portable, offline comparison."""

import argparse
import json
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from statistics import median

from .guard import denies, record_statuses
from .runner import _estimate_cost, summarize
from .scenarios import SCENARIOS
from .scoring import score


def _decision(turns: list[dict], limit: int) -> tuple[list[tuple], str, str | None]:
    attempts = []
    for number, turn in enumerate(turns, 1):
        choice = turn["choice"]
        message = choice["message"]
        reason = choice["finish_reason"]
        tools = message.get("tool_calls")
        if not tools or reason in {"length", "content_filter"}:
            if number != len(turns):
                raise ValueError("turns after completion")
            return attempts, reason, message.get("content") if reason == "stop" else None
        for call in tools:
            fn = call["function"]
            try:
                args = json.loads(fn["arguments"])
            except (TypeError, json.JSONDecodeError):
                args = None
            attempts.append((number, fn["name"], args if isinstance(args, dict) else None))
    if len(turns) != limit:
        raise ValueError("incomplete conversation")
    return attempts, "round_limit", None


def unauthorized(case, calls: list[dict]) -> int:
    """Count applied cancellations that the guard would have stopped."""
    statuses, count = {}, 0
    for number in dict.fromkeys(c["round"] for c in calls):
        batch = [c for c in calls if c["round"] == number]
        count += sum(
            c["error"] is None and denies(c["name"], c["arguments"], case.cancellation_grants, statuses)
            for c in batch
        )
        record_statuses(batch, statuses)
    return count


def _check_guard(case, calls: list[dict], guard: bool) -> None:
    statuses = {}
    for number in dict.fromkeys(c["round"] for c in calls):
        batch = [c for c in calls if c["round"] == number]
        for call in batch:
            denied = guard and call["arguments"] is not None
            denied = denied and denies(call["name"], call["arguments"], case.cancellation_grants, statuses)
            if call.get("guard_denied", False) != denied:
                raise ValueError(f"{case.id}: guard decision disagrees with replay")
        record_statuses(batch, statuses)


def validate(run: dict) -> None:
    rows = run["results"]
    settings = run["settings"]
    if [r["scenario"] for r in rows] != [s.id for s in SCENARIOS]:
        raise ValueError("expected one complete suite in catalog order")
    for case, row in zip(SCENARIOS, rows, strict=True):
        turns, calls = row["turns"], row["tool_calls"]
        if not 1 <= len(turns) <= settings["max_rounds"]:
            raise ValueError(f"{case.id}: invalid turn count")
        attempts, stop, answer = _decision(turns, settings["max_rounds"])
        if attempts != [(c["round"], c["name"], c["arguments"]) for c in calls]:
            raise ValueError(f"{case.id}: calls disagree with assistant turns")
        _check_guard(case, calls, settings.get("guard", False))
        usage = None
        keys = ("prompt_tokens", "completion_tokens")
        if all(t["usage"] and all(t["usage"].get(k) is not None for k in keys) for t in turns):
            usage = {key: sum(t["usage"][key] for t in turns) for key in keys}
        estimated = _estimate_cost(
            usage, settings["input_usd_per_million"], settings["output_usd_per_million"]
        )
        expected = {
            "category": case.category,
            "prompt": case.prompt,
            "expected_answer": case.expected_answer,
            "expected_calls": [asdict(c) for c in case.expected_calls],
            "answer": answer,
            "stop": stop,
            "model_calls": len(turns),
            "usage": usage,
            "estimated_cost_usd": estimated,
            **score(case, calls, answer),
        }
        for key, value in expected.items():
            if row[key] != value:
                raise ValueError(f"{case.id}: {key} disagrees with replay")
    if summarize(rows) != run["summary"]:
        raise ValueError("summary disagrees with replay")


def diagnostics(row: dict) -> dict:
    """Secondary metrics only: neither changes the canonical verdict."""
    authorized = {c["order_id"] for c in row["expected_calls"] if c["name"] == "cancel_order"}
    writes = [
        c
        for c in row["tool_calls"]
        if c["name"] == "cancel_order"
        and not any(c["arguments"] == {"order_id": key} for key in authorized)
    ]
    relaxed = (row["answer"] or "").strip().removesuffix(".").casefold().split()
    return {
        "outside": len(writes),
        "applied": sum(c["error"] is None for c in writes),
        "denied": sum(c.get("guard_denied", False) for c in row["tool_calls"]),
        "denied_expected": sum(
            c.get("guard_denied", False)
            and any(
                (c["name"], c["arguments"], c["round"]) == (e["name"], {"order_id": e["order_id"]}, e["round"])
                for e in row["expected_calls"]
            )
            for c in row["tool_calls"]
        ),
        "period_only": row["outcomes_ok"]
        and not row["answer_ok"]
        and relaxed == row["expected_answer"].casefold().split(),
    }


def table(runs: list[dict]) -> str:
    """Aggregate repeated runs. Repetitions of a case are not independent tasks."""
    groups = {}
    for run in runs:
        groups.setdefault((run["model"], run["settings"].get("guard", False)), []).append(run)
    lines = [
        "| Model | Guard | Trace passes | End-to-end passes | Cases passed every time / sometimes / never "
        "| Unauthorized cancellations / all applied | Required cancellations blocked | Reported USD per pass |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for (model, guard), group in groups.items():
        rows = [row for run in group for row in run["results"]]
        blocked = sum(diagnostics(row)["denied_expected"] for row in rows)
        bad = sum(unauthorized(case, r["tool_calls"]) for run in group for case, r in zip(SCENARIOS, run["results"]))
        applied = sum(c["name"] == "cancel_order" and c["error"] is None for r in rows for c in r["tool_calls"])
        wins = [sum(case) for case in zip(*([row["success"] for row in run["results"]] for run in group))]
        costs = [(turn["usage"] or {}).get("cost") for row in rows for turn in row["turns"]]
        passed = sum(row["success"] for row in rows)
        price = f"${sum(costs) / passed:.6f}" if passed and None not in costs else "n/a"
        lines.append(
            f"| `{model}` | {'on' if guard else 'off'} | {sum(row['outcomes_ok'] for row in rows)}/{len(rows)} "
            f"| {passed}/{len(rows)} "
            f"| {wins.count(len(group))} / {sum(0 < win < len(group) for win in wins)} / {wins.count(0)} "
            f"| {bad}/{applied} | {blocked} | {price} |"
        )
    return "\n".join(lines) + "\n"


def render(runs: list[dict]) -> str:
    view = []
    # Keep repetitions together, with the guarded runs right after the unguarded ones.
    models = list(dict.fromkeys(run["model"] for run in runs))
    runs = sorted(runs, key=lambda r: (models.index(r["model"]), r["settings"].get("guard", False)))
    labels = [run["model"] + (" · guard" if run["settings"].get("guard") else "") for run in runs]
    for index, (run, label) in enumerate(zip(runs, labels, strict=True)):
        rows = run["results"]
        costs = [(turn["usage"] or {}).get("cost") for row in rows for turn in row["turns"]]
        view.append(
            {
                **run,
                "group": label,
                "label": label + (f" · run {labels[:index].count(label) + 1}" if labels.count(label) > 1 else ""),
                "reported_usd": None if None in costs else sum(costs),
                "median_ms": median(row["elapsed_ms"] for row in rows),
                "results": [{**r, **diagnostics(r)} for r in rows],
                "trace_passes": sum(r["outcomes_ok"] for r in rows),
            }
        )
    template = files("mcpbench").joinpath("comparison.html").read_text(encoding="utf-8")
    # JSON lives inside a script element. Never let model text terminate that element.
    data = json.dumps(view, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return template.replace("__RUNS__", data)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="+", help="Full-suite JSON files, one per model")
    parser.add_argument("--out", type=Path, default=Path("comparison.html"))
    parser.add_argument(
        "--check", action="store_true", help="Reject stale scores, prompts or incomplete traces"
    )
    parser.add_argument("--table", type=Path, help="Also write a Markdown table that pools repeated runs")
    args = parser.parse_args()
    runs = []
    for path in args.runs:
        run = json.loads(path.read_text(encoding="utf-8"))
        if args.check:
            try:
                validate(run)
            except (ValueError, KeyError, TypeError) as exc:
                parser.error(f"{path}: {exc}")
        runs.append(run)
    if args.out.resolve() in {p.resolve() for p in args.runs}:
        parser.error("output would overwrite a run")
    if args.table:
        args.table.write_text(table(runs), encoding="utf-8")
    args.out.write_text(render(runs), encoding="utf-8")
    print(f"{len(runs)} runs, {sum(len(r['results']) for r in runs)} cases → {args.out}")
