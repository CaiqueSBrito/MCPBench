"""Command-line interface."""
import argparse
import asyncio
import json
import os

from .runner import run_all, run_scenario
from .scenarios import SCENARIOS, get_scenario


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark OpenAI-compatible tool calls through MCP stdio")
    parser.add_argument("scenario", nargs="?", choices=[s.id for s in SCENARIOS] + ["all"], default="all")
    parser.add_argument("--model", default=os.environ.get("MCPBENCH_MODEL", "gpt-4o-mini"))
    parser.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL"))
    parser.add_argument("--api-key", default=os.environ.get("OPENAI_API_KEY"))
    parser.add_argument("--server-command", nargs="+", help="Command to start an MCP stdio server")
    parser.add_argument("--json", action="store_true", help="Print complete machine-readable report")
    args = parser.parse_args()
    options = {"model": args.model, "base_url": args.base_url, "api_key": args.api_key, "server_command": args.server_command}
    report = asyncio.run(run_all(**options) if args.scenario == "all" else run_scenario(get_scenario(args.scenario), **options))
    if args.json:
        print(json.dumps(report, indent=2))
        return
    if "results" in report:
        for result in report["results"]:
            print(f"{'PASS' if result['success'] else 'FAIL'} {result['scenario']}: calls={result['tool_call_names']} latency={result['elapsed_ms']:.0f}ms cost={result['estimated_cost_usd']}")
        summary = report["summary"]
        print(f"{summary['passed']}/{summary['scenarios']} passed; {summary['success_rate']:.0%}; {summary['tool_calls']} tool calls")
    else:
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
