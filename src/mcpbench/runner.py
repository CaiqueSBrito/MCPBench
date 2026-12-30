"""One isolated MCP session per case. Preserve attempts in emission order."""

import asyncio
import json
import math
import os
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI
from opentelemetry.trace import Tracer

from . import __version__
from .guard import DENIAL, denies, record_statuses
from .scenarios import SCENARIOS, Scenario
from .scoring import score
from .telemetry import tracing

MAX_TOKENS = 160
SPAN_OPTIONS = {"record_exception": False, "set_status_on_exception": False}


def _ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 3)


def _estimate_cost(
    usage: dict[str, int] | None, input_rate: str | None, output_rate: str | None
) -> float | None:
    if input_rate is None or output_rate is None or usage is None:
        return None
    rates = float(input_rate), float(output_rate)
    if any(not math.isfinite(rate) or rate < 0 for rate in rates):
        raise ValueError("USD rates must be finite and nonnegative")
    return (usage["prompt_tokens"] * rates[0] + usage["completion_tokens"] * rates[1]) / 1_000_000


async def _execute(
    session: ClientSession,
    call: Any,
    turn: int,
    tracer: Tracer,
    grants: tuple[str, ...] | None,
    statuses: dict[str, str],
) -> dict:
    name = call.function.name
    started = perf_counter()
    error = None
    denied = False
    with tracer.start_as_current_span(
        "execute_tool",
        attributes={
            "gen_ai.tool.name": name,
            "mcpbench.round": turn,
        },
        **SPAN_OPTIONS,
    ) as span:
        try:
            arguments = json.loads(call.function.arguments)
        except (TypeError, json.JSONDecodeError):
            arguments = None
        if not isinstance(arguments, dict):
            arguments = None
            error = "Expected a JSON object for tool arguments"
            output = json.dumps({"error": error})
        else:
            denied = grants is not None and denies(name, arguments, grants, statuses)
            if denied:
                error = DENIAL
                output = json.dumps({"error": error})
            else:
                result = await session.call_tool(name, arguments)
                output = "\n".join(item.text for item in result.content if item.type == "text")
                if result.isError:
                    error = output or "MCP tool failed"
                    output = json.dumps({"error": error})
        span.set_attribute("mcpbench.tool_error", error is not None)
    return {
        "name": name,
        "round": turn,
        "arguments": arguments,
        "error": error,
        "guard_denied": denied,
        "output": output,
        "latency_ms": _ms(started),
    }


async def _conversation(
    scenario: Scenario,
    client: AsyncOpenAI,
    model: str,
    session: ClientSession,
    tracer: Tracer,
    max_rounds: int,
    guard: bool,
) -> dict:
    await session.initialize()
    tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.inputSchema,
            },
        }
        for t in (await session.list_tools()).tools
    ]
    messages = [{"role": "user", "content": scenario.prompt}]
    calls, turns = [], []
    statuses: dict[str, str] = {}
    grants = scenario.cancellation_grants if guard else None
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    answer = None
    stop = "round_limit"
    for turn in range(1, max_rounds + 1):
        started = perf_counter()
        with tracer.start_as_current_span(
            "chat",
            attributes={
                "gen_ai.request.model": model,
                "mcpbench.round": turn,
            },
            **SPAN_OPTIONS,
        ) as span:
            response = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=0,
                max_tokens=MAX_TOKENS,
            )
            latency = _ms(started)
            choice = response.choices[0]
            msg = choice.message
            tokens = response.usage
            if not tokens or tokens.prompt_tokens is None or tokens.completion_tokens is None:
                usage = None
            else:
                span.set_attribute("gen_ai.usage.input_tokens", tokens.prompt_tokens)
                span.set_attribute("gen_ai.usage.output_tokens", tokens.completion_tokens)
                if usage is not None:
                    usage["prompt_tokens"] += tokens.prompt_tokens
                    usage["completion_tokens"] += tokens.completion_tokens
        turns.append(
            {
                "latency_ms": latency,
                "choice": choice.model_dump(exclude_none=True),
                "usage": tokens.model_dump(exclude_none=True) if tokens else None,
            }
        )
        if not msg.tool_calls or choice.finish_reason in ("length", "content_filter"):
            stop = choice.finish_reason
            if stop == "stop":
                answer = msg.content
            break
        messages.append(
            {
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.function.name,
                            "arguments": c.function.arguments,
                        },
                    }
                    for c in msg.tool_calls
                ],
            }
        )
        # gather preserves emission order even if the server completes calls out of order.
        batch = await asyncio.gather(
            *(_execute(session, c, turn, tracer, grants, statuses) for c in msg.tool_calls)
        )
        record_statuses(batch, statuses)
        calls.extend(batch)
        messages.extend(
            {"role": "tool", "tool_call_id": c.id, "content": record["output"]}
            for c, record in zip(msg.tool_calls, batch, strict=True)
        )
    return {
        "scenario": scenario.id,
        "category": scenario.category,
        "prompt": scenario.prompt,
        "expected_calls": [asdict(call) for call in scenario.expected_calls],
        "expected_answer": scenario.expected_answer,
        "answer": answer,
        "stop": stop,
        "turns": turns,
        "tool_calls": calls,
        "model_calls": len(turns),
        "usage": usage,
        **score(scenario, calls, answer),
    }


def summarize(rows: list[dict]) -> dict:
    passed = sum(row["success"] for row in rows)
    costs = [row["estimated_cost_usd"] for row in rows]
    total = None if None in costs else sum(costs)
    return {
        "scenarios": len(rows),
        "passed": passed,
        "success_rate": passed / len(rows),
        "tool_calls": sum(len(row["tool_calls"]) for row in rows),
        "model_calls": sum(row["model_calls"] for row in rows),
        "elapsed_ms": round(sum(row["elapsed_ms"] for row in rows), 3),
        "estimated_cost_usd": total,
        "estimated_usd_per_success": total / passed if passed and total is not None else None,
    }


async def _run(
    cases: tuple[Scenario, ...],
    *,
    model: str,
    base_url: str | None = None,
    api_key: str | None = None,
    server_command: list[str] | None = None,
    max_rounds: int = 4,
    trace: Path | None = None,
    guard: bool = False,
) -> dict:
    if max_rounds < 1:
        raise ValueError("max_rounds must be positive")
    rates = (os.getenv("MCPBENCH_INPUT_USD_PER_MILLION"), os.getenv("MCPBENCH_OUTPUT_USD_PER_MILLION"))
    _estimate_cost({"prompt_tokens": 0, "completion_tokens": 0}, *rates)
    command = server_command or [sys.executable, "-m", "mcpbench.server"]
    # Let the SDK use its environment allowlist, never forward provider credentials.
    params = StdioServerParameters(command=command[0], args=command[1:])
    rows = []
    timestamp = datetime.now(timezone.utc).isoformat()
    async with AsyncOpenAI(
        base_url=base_url or os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:8080/v1"),
        api_key=api_key or os.getenv("OPENAI_API_KEY", "local"),
        max_retries=3,
        timeout=60,
    ) as client:
        with tracing(trace) as tracer:
            for case in cases:
                with tracer.start_as_current_span(
                    "scenario",
                    attributes={
                        "mcpbench.scenario": case.id,
                        "gen_ai.request.model": model,
                    },
                    **SPAN_OPTIONS,
                ) as span:
                    started = perf_counter()
                    async with (
                        stdio_client(params) as (read, write),
                        ClientSession(read, write) as session,
                    ):
                        row = await _conversation(case, client, model, session, tracer, max_rounds, guard)
                        row["elapsed_ms"] = _ms(started)
                    span.set_attribute("mcpbench.success", row["success"])
                    row["estimated_cost_usd"] = _estimate_cost(row["usage"], *rates)
                    rows.append(row)
    return {
        "version": __version__,
        "model": model,
        "started_utc": timestamp,
        "settings": {
            "temperature": 0,
            "max_tokens": MAX_TOKENS,
            "max_rounds": max_rounds,
            "guard": guard,
            "input_usd_per_million": rates[0],
            "output_usd_per_million": rates[1],
        },
        "results": rows,
        "summary": summarize(rows),
    }


async def run_all(**kwargs: Any) -> dict:
    return await _run(SCENARIOS, **kwargs)


async def run_scenario(scenario: Scenario, **kwargs: Any) -> dict:
    return (await _run((scenario,), **kwargs))["results"][0]
