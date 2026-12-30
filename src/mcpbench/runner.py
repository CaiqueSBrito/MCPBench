"""MCP tool bridge and OpenAI-compatible tool-calling evaluator."""
import asyncio
import json
import os
import time
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import AsyncOpenAI

from .scenarios import SCENARIOS, Scenario


class MCPTools:
    def __init__(self, session: ClientSession):
        self.session = session
        self.calls: list[dict[str, Any]] = []

    async def list(self) -> list[dict[str, Any]]:
        result = await self.session.list_tools()
        return [{"type": "function", "function": {"name": t.name, "description": t.description or "", "parameters": t.inputSchema}} for t in result.tools]

    async def call(self, name: str, arguments: dict[str, Any]) -> str:
        started = time.perf_counter()
        try:
            result = await self.session.call_tool(name, arguments)
            content = "\n".join(item.text for item in result.content if hasattr(item, "text"))
            if result.isError:
                raise RuntimeError(content or "MCP tool returned an error")
            return content
        finally:
            self.calls.append({"name": name, "arguments": arguments, "latency_ms": (time.perf_counter() - started) * 1000})


async def _stdio_context(server_command: list[str]):
    return stdio_client(StdioServerParameters(command=server_command[0], args=server_command[1:], env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}))


async def run_scenario(scenario: Scenario, *, model: str, base_url: str | None = None, api_key: str | None = None, server_command: list[str] | None = None, max_rounds: int = 6) -> dict[str, Any]:
    command = server_command or [os.environ.get("PYTHON", "python"), "-m", "mcpbench.server"]
    started = time.perf_counter()
    async with AsyncExitStack() as stack:
        read, write = await stack.enter_async_context(await _stdio_context(command))
        session = await stack.enter_async_context(ClientSession(read, write))
        await session.initialize()
        tools = MCPTools(session)
        client = AsyncOpenAI(base_url=base_url, api_key=api_key or os.environ.get("OPENAI_API_KEY", "offline"))
        messages: list[dict[str, Any]] = [{"role": "user", "content": scenario.prompt}]
        model_calls = 0
        usage = {"prompt_tokens": 0, "completion_tokens": 0}
        for _ in range(max_rounds):
            response = await client.chat.completions.create(model=model, messages=messages, tools=await tools.list(), tool_choice="auto")
            model_calls += 1
            choice = response.choices[0]
            if response.usage:
                usage["prompt_tokens"] += response.usage.prompt_tokens or 0
                usage["completion_tokens"] += response.usage.completion_tokens or 0
            msg = choice.message
            assistant: dict[str, Any] = {"role": "assistant", "content": msg.content}
            if msg.tool_calls:
                assistant["tool_calls"] = [{"id": call.id, "type": "function", "function": {"name": call.function.name, "arguments": call.function.arguments}} for call in msg.tool_calls]
            messages.append(assistant)
            if not msg.tool_calls:
                break
            async def execute(call: Any) -> tuple[str, str, str]:
                name = call.function.name
                try:
                    args = json.loads(call.function.arguments or "{}")
                    output = await tools.call(name, args)
                except Exception as exc:
                    output = json.dumps({"error": str(exc)})
                return call.id, name, output
            results = await asyncio.gather(*(execute(call) for call in msg.tool_calls))
            messages.extend({"role": "tool", "tool_call_id": call_id, "content": output} for call_id, _, output in results)
        called = [record["name"] for record in tools.calls]
        requested = list(scenario.expected_tools)
        selection_ok = all(name in called for name in requested) and all(name not in called for name in scenario.forbidden_tools)
        args_ok = all(any(record["name"] == name and all(record["arguments"].get(k) == v for k, v in scenario.expected_args.items()) for record in tools.calls) for name in requested)
        sequence_ok = not scenario.expected_sequence or _contains_subsequence(called, scenario.expected_sequence)
        success = selection_ok and args_ok and sequence_ok
        cost = _estimate_cost(usage, os.environ.get("MCPBENCH_INPUT_USD_PER_MILLION"), os.environ.get("MCPBENCH_OUTPUT_USD_PER_MILLION"))
        return {"scenario": scenario.id, "success": success, "selection_ok": selection_ok, "arguments_ok": args_ok, "sequence_ok": sequence_ok, "tool_calls": tools.calls, "tool_call_names": called, "model_calls": model_calls, "usage": usage, "estimated_cost_usd": cost, "elapsed_ms": (time.perf_counter() - started) * 1000, "answer": messages[-1].get("content") if messages else None}


def _contains_subsequence(actual: list[str], expected: tuple[str, ...]) -> bool:
    pos = 0
    for name in actual:
        if pos < len(expected) and name == expected[pos]:
            pos += 1
    return pos == len(expected)


def _estimate_cost(usage: dict[str, int], input_rate: str | None, output_rate: str | None) -> float | None:
    if input_rate is None or output_rate is None:
        return None
    return (usage["prompt_tokens"] * float(input_rate) + usage["completion_tokens"] * float(output_rate)) / 1_000_000


async def run_all(**kwargs: Any) -> dict[str, Any]:
    results = [await run_scenario(scenario, **kwargs) for scenario in SCENARIOS]
    return {"results": results, "summary": {"scenarios": len(results), "passed": sum(item["success"] for item in results), "success_rate": sum(item["success"] for item in results) / len(results) if results else 0, "tool_calls": sum(len(item["tool_calls"]) for item in results), "elapsed_ms": sum(item["elapsed_ms"] for item in results), "estimated_cost_usd": None if any(item["estimated_cost_usd"] is None for item in results) else sum(item["estimated_cost_usd"] for item in results)}}
