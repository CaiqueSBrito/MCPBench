"""Runnable no-paid-call demonstration of the real MCP stdio order server."""

import asyncio
import os

from mcpbench.runner import run_scenario
from mcpbench.scenarios import get_scenario


async def main() -> None:
    # Point OPENAI_BASE_URL at an OpenAI-compatible local model server first.
    result = await run_scenario(
        get_scenario("lookup"),
        model=os.environ.get("MCPBENCH_MODEL", "local-model"),
        base_url=os.environ.get("OPENAI_BASE_URL", "http://localhost:8000/v1"),
        api_key=os.environ.get("OPENAI_API_KEY", "local"),
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
