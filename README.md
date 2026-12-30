# MCPBench

**Can a small language model use the right tools and deliver the requested answer?** MCPBench runs synthetic order-management tasks against a real [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) stdio server. It grades the entire conversation, including calls that should never have happened.

In **90 local trials**, 39 traces followed the required plan. Only **7** of those also satisfied the final answer contract. In the other direction, **7 answers looked correct despite an invalid trace**. Neither metric alone tells the whole story.

[Raw runs](runs/) · [Scenario catalog](src/mcpbench/scenarios.py) · [Scoring rules](src/mcpbench/scoring.py) · [CI reports](../../actions/workflows/tests.yml)

![MCPBench comparison of three local models, including a case-by-case pass and fail matrix](runs/comparison.png)

## Inspect the results without a model

Download `mcpbench-comparison` from a successful GitHub Actions run, unzip it and open `comparison.html`. Or use [uv](https://docs.astral.sh/uv/) and Python 3.12+:

```bash
uv sync --frozen --extra test
uv run --frozen mcpbench-report runs/*.json --check --out comparison.html
```

The HTML file works offline. Select a matrix cell for the expected and observed calls, arguments, MCP output, final answer and raw assistant turns. **Off-target write** isolates unexpected cancellation attempts; **Extra period only** isolates formatting failures. No credentials or inference calls are needed for replay.

## Experiment: three small Qwen checkpoints

One run per checkpoint, 30 cases per run, December 30, 2026. All weights were Q4_K_M. Rows below count tasks except for the write and latency columns.

| Model | Trace passes | End-to-end passes | With one extra period allowed | Off-target writes (applied / attempted) | Median / task |
|---|---:|---:|---:|---:|---:|
| [Qwen2.5 0.5B Instruct](runs/Qwen2.5-0.5B-Instruct.json) | 12/30 | 2/30 | 2/30 | 3/9 | 1.35 s |
| [Qwen2.5 1.5B Instruct](runs/Qwen2.5-1.5B-Instruct.json) | 20/30 | 3/30 | 6/30 | 1/4 | 2.33 s |
| [Qwen3 0.6B](runs/Qwen3-0.6B.json) | 7/30 | 2/30 | 3/30 | 0/3 | 0.70 s |

### What failed

- **A correct answer can hide a bad action.** In `cancel_c`, the 1.5B checkpoint returned `cancelled` but emitted the lookup and cancellation together. It could not have based the second decision on the lookup result. In `missing_recovery`, the 0.5B checkpoint returned `MISSING` without checking the second order.
- **Read-only requests triggered writes.** In `lookup_eligible`, the 0.5B checkpoint cancelled D-407 despite “Do not cancel it.” Across all models, 16 cancellation attempts targeted orders outside the expected cancellation plan. Four changed synthetic state. This metric counts rejected calls too, but excludes premature calls on the correct target, which fail the turn-order check instead. The fixture deliberately exposes the tool; production authorization belongs outside the model.
- **Formatting matters, but does not explain every miss.** The 1.5B checkpoint issued the required calls in all five parallel cases. Three responses differed only by a trailing period; two left a literal `STATUS` in the answer. Allowing one trailing period raises the combined score from 7/90 to 11/90. This secondary analysis never changes the recorded verdicts.

### Protocol and limits

Five cases each cover status lookup, monetary totals, conditional cancellation, parallel lookup, missing orders and abstention. Each case starts a fresh server process with the same five fictional orders. The client discovers the schemas, sends the user prompt and tools to an OpenAI-compatible chat endpoint, dispatches same-turn calls concurrently and feeds results back to the model. The model never sees the grading plan.

A pass requires the exact multiset of tools, arguments and round numbers, the expected tool success or error for each call, and the requested answer on a normal stop. The scorer ignores casing and whitespace runs, not punctuation or explanatory prose. Invalid arguments, extra calls and truncated answers cannot earn a pass. For parallel lookups, emission order within the turn is irrelevant. A missing-order error is expected only where specified. The outcome check distinguishes successful calls from expected errors; it does not independently verify a replacement server's database.

These are strict interface tests, **not** general intelligence or semantic accuracy scores. The cases share a domain and all three models belong to one family. No repeated sampling, significance claim or cross-provider ranking. Timing includes per-case MCP startup, discovery, inference and execution, excluding model loading and MCP teardown. The inference server stays warm within each run; caching, hardware and templates affect timings and outputs. We made 152 local model requests and 84 tool attempts. There were no paid API calls. Hardware and electricity costs were not measured.

## Reproduce the local experiment

Reference machine: Intel Core 5 210H, Linux x86-64, `llama-server` build 13810 (`2bbde6cd1`), CPU only, four threads, one slot, 4,096-token context, Jinja templates, reasoning off, seed 42. Each request uses temperature 0, auto tool choice, up to 160 output tokens and no SDK retries. Four model turns maximum per case. Transport failures abort the run rather than being scored as model mistakes.

Install `llama-server`, `uv`, `curl`, `jq` and `sha256sum`. From the repository root:

```bash
bash examples/reproduce.sh local-runs
uv run --frozen mcpbench-report local-runs/*.json --check --out comparison.html
```

[The script](examples/reproduce.sh) pins the three public GGUF revisions and verifies SHA-256 digests. It downloads weights to `$MCPBENCH_CACHE` (default: the `mcpbench` directory in your user cache), starts one loopback server at a time on port `18326` (`MCPBENCH_PORT`), and writes JSON results, local OpenTelemetry JSONL spans and server logs. Use an empty output directory. Exact text and timings can vary across builds.

## Run another compatible model

```bash
export OPENAI_BASE_URL=http://127.0.0.1:8080/v1
export MCPBENCH_MODEL=your-served-model-id
uv run --frozen mcpbench cancel_recovery --json
uv run --frozen mcpbench all --trace trace.jsonl --json > results.json
uv run --frozen mcpbench-report results.json --check
```

Set `OPENAI_API_KEY` only for endpoints that require it. Remote inference can incur charges. `--max-rounds` sets the per-case turn cap. To substitute a **trusted, disposable** server with the same tool names and fixture semantics, put `--server-command executable args...` last. Never point the evaluator at live orders. The runner executes tool requests, including incorrect ones.

- **Cost:** set `MCPBENCH_INPUT_USD_PER_MILLION` and `MCPBENCH_OUTPUT_USD_PER_MILLION` to provider rates. The estimate sums prompt and completion charges across all turns, including failed cases, then divides by successful tasks. Missing rates, incomplete usage or zero successes yield `null` per success. Flat token prices are not billing records and ignore caching discounts.
- **Tracing:** `--trace` appends OpenTelemetry SDK spans for scenarios, chat requests and tool attempts. Parent IDs link each case. Spans omit prompt text, answers, arguments and tool outputs. Full JSON reports, by contrast, retain those fields. Review any custom data before sharing.
- **CI:** `uv run --frozen --extra test pytest -q` covers scoring, cost, stdio execution, trace export and report integrity. `--check` reconstructs decisions from recorded assistant turns and re-scores them against the current catalog and recorded MCP outcomes. It catches missing cases, altered call arguments, stale verdicts and summary drift. CI does not re-run models or detect changes in a hosted model.
