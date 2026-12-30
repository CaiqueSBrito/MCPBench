"""Validate full-suite runs and produce a portable, offline comparison."""

import argparse
import json
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from statistics import median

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
        "period_only": row["outcomes_ok"]
        and not row["answer_ok"]
        and relaxed == row["expected_answer"].casefold().split(),
    }


def render(runs: list[dict]) -> str:
    view = []
    for run in runs:
        rows = run["results"]
        view.append(
            {
                **run,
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
    args.out.write_text(render(runs), encoding="utf-8")
    print(f"{len(runs)} runs, {sum(len(r['results']) for r in runs)} cases → {args.out}")
