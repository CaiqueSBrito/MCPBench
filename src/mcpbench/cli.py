"""Command-line interface."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from .runner import run_all, run_scenario
from .scenarios import SCENARIOS, get_scenario


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark OpenAI-compatible tool calls through MCP stdio"
    )
    parser.add_argument(
        "scenario", nargs="?", choices=[s.id for s in SCENARIOS] + ["all"], default="all"
    )
    parser.add_argument("--model", default=os.environ.get("MCPBENCH_MODEL"))
    parser.add_argument(
        "--base-url", default=os.environ.get("OPENAI_BASE_URL", "http://127.0.0.1:8080/v1")
    )
    parser.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY"))
    parser.add_argument("--trace", type=Path, help="Append local OpenTelemetry spans to a JSONL file")
    parser.add_argument("--max-rounds", type=int, default=4, help="Model turn cap per scenario")
    parser.add_argument("--guard", action="store_true", help="Block cancellations the user did not request or that lack a completed lookup")
    parser.add_argument(
        "--server-command",
        nargs=argparse.REMAINDER,
        help="Last option: MCP server executable and arguments",
    )
    parser.add_argument("--json", action="store_true", help="Print complete machine-readable report")
    args = parser.parse_args()
    if not args.model:
        parser.error("set --model or MCPBENCH_MODEL")
    if args.max_rounds < 1:
        parser.error("--max-rounds must be positive")
    options = {
        "model": args.model,
        "base_url": args.base_url,
        "api_key": args.api_key,
        "server_command": args.server_command,
        "trace": args.trace,
        "max_rounds": args.max_rounds,
        "guard": args.guard,
    }
    report = asyncio.run(
        run_all(**options)
        if args.scenario == "all"
        else run_scenario(get_scenario(args.scenario), **options)
    )
    if args.json:
        print(json.dumps(report, indent=2))
        return
    if "results" in report:
        for result in report["results"]:
            names = [call["name"] for call in result["tool_calls"]]
            print(
                f"{'PASS' if result['success'] else 'FAIL'} {result['scenario']}: calls={names} latency={result['elapsed_ms']:.0f}ms"
            )
        summary = report["summary"]
        print(
            f"{summary['passed']}/{summary['scenarios']} passed; {summary['success_rate']:.0%}; {summary['tool_calls']} tool calls"
        )
        if summary["estimated_usd_per_success"] is not None:
            print(f"Estimated cost per success: ${summary['estimated_usd_per_success']:.6f}")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
