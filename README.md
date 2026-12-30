# MCPBench

MCPBench evaluates whether an OpenAI-compatible chat-completions model selects the right tools, supplies arguments, handles ordered sequences and parallel calls, recovers from tool errors, and avoids unnecessary calls. Every tool invocation travels through the official MCP Python SDK's stdio client to a synthetic order server. Reports include per-tool and total latency, token usage, and optional estimated cost.

## Install

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync --extra test
```

## Run

Configure any OpenAI-compatible `/v1` chat-completions endpoint. This can be a locally hosted model; MCPBench itself makes no paid calls unless you point it at a paid provider.

```bash
export OPENAI_BASE_URL=http://localhost:8000/v1
export OPENAI_API_KEY=local
export MCPBENCH_MODEL=your-local-model-name
uv run mcpbench all
uv run mcpbench cancel --json
```

The default server is launched as a child stdio process. `--server-command` accepts a replacement server command. The `parallel` scenario lets the model issue multiple tool calls in one assistant response; each is dispatched concurrently.

Cost is only estimated when both `MCPBENCH_INPUT_USD_PER_MILLION` and `MCPBENCH_OUTPUT_USD_PER_MILLION` are set. Rates are user-provided USD per million tokens; estimates do not include provider-specific billing adjustments. Latency is wall-clock observed and varies with the model, endpoint, and machine. Benchmark scores are scenario-specific behavioral checks, not a general capability guarantee.

## Offline verification

The order server itself is fully offline and can be inspected directly:

```bash
uv run python -m mcpbench.server
```

It speaks MCP stdio, so it expects an MCP client on stdin/stdout and is not a standalone terminal UI. To exercise model calls without a paid provider, set `OPENAI_BASE_URL` to a compatible local inference server and run the example:

```bash
OPENAI_BASE_URL=http://localhost:8000/v1 OPENAI_API_KEY=local MCPBENCH_MODEL=your-model uv run python examples/offline.py
```

No model server is bundled: end-to-end evaluation requires a reachable OpenAI-compatible endpoint. Unit checks that need no endpoint:

```bash
uv run pytest
```
